"""Convert complete wire records to Parquet and fit only from prior sessions."""

import json, struct, datetime as dt, os, hashlib
from pathlib import Path
import numpy as np
import pyarrow as pa, pyarrow.parquet as pq
from engine import save, read
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import candle_jobs as jobs


def records(f):
    with f.open("rb") as src:
        while h := src.read(12):
            if len(h) != 12:
                raise ValueError("Partial wire header")
            stamp, n = struct.unpack("<qI", h)
            if not 2 <= n <= 16777216:
                raise ValueError("Bad wire size")
            payload = src.read(n)
            if len(payload) != n:
                raise ValueError("Partial wire record")
            yield stamp, payload


def prices(payload, token):
    n = int.from_bytes(payload[:2], "big")
    k = 2
    for _ in range(n):
        length = int.from_bytes(payload[k : k + 2], "big")
        k += 2
        b = payload[k : k + length]
        k += length
        if length == 32 and len(b) == 32 and int.from_bytes(b[:4], "big") == token:
            yield int.from_bytes(b[4:8], "big") / 100, int.from_bytes(
                b[28:32], "big"
            ) * 1000


def convert(folder, token):
    schema = pa.schema([("receive_ms", pa.int64()), ("packet", pa.binary())])
    tmp = folder / "wire.tmp"
    ticks = []
    batch = []
    count = 0
    digest = hashlib.sha256()
    with pq.ParquetWriter(tmp, schema, compression="zstd") as dest:
        for stamp, payload in records(folder / "wire.bin"):
            for price, at in prices(payload, token):
                if abs(stamp - at) <= 3000 and price > 0:
                    ticks.append((stamp, price))
            digest.update(payload)
            count += 1
            batch.append(dict(receive_ms=stamp, packet=payload))
            if len(batch) >= 2000:
                dest.write_table(pa.Table.from_pylist(batch, schema=schema))
                batch = []
        if batch:
            dest.write_table(pa.Table.from_pylist(batch, schema=schema))
    verify = hashlib.sha256()
    parquet = pq.ParquetFile(tmp)
    for block in parquet.iter_batches(batch_size=2000):
        for blob in block.column(1).to_pylist():
            verify.update(blob)
    if (
        not ticks
        or parquet.metadata.num_rows != count
        or verify.digest() != digest.digest()
    ):
        raise ValueError("No usable index stream")
    tmp.replace(folder / "wire.parquet")
    return np.asarray(ticks), digest.hexdigest(), count


def labels(samples, ticks):
    times = ticks[:, 0]
    if np.any(np.diff(times) < 0):
        raise ValueError("Receive clock moved backwards")
    output = []
    last = {}
    for r in samples:
        t = r["at"]
        side = r["contract"]["side"]
        if t - last.get(side, -30000) < 30000:
            continue
        i, j = np.searchsorted(times, [t, t + 300000], side="right")
        if (
            i == j
            or times[j - 1] < t + 297000
            or np.diff(np.r_[t, times[i:j]]).max() > 5000
        ):
            continue
        moves = (ticks[i:j, 1] - r["index"]) * side
        hit = np.flatnonzero(abs(moves) >= 10)
        ok = int(bool(len(hit)) and moves[hit[0]] >= 10)
        stops = np.flatnonzero(moves <= -10)
        before = moves[: stops[0]] if len(stops) else moves
        best = float(max(0, before.max())) if len(before) else 0.0
        output.append(
            dict(
                t=t,
                x=r["x"],
                y=ok,
                hit15=best >= 15,
                hit20=best >= 20,
                side=side,
                setup=r["setup"],
                prob=r["prob"],
            )
        )
        last[side] = t
    return output


def train(root):
    days = sorted(root.glob("????-??-??/features.json"))
    days = [f for f in days if read(f)["rows"]]
    report = dict(
        sessions=len(days), approved=False, reason="Need at least 40 recorded sessions"
    )
    if len(days) < 40:
        return report
    hold = 120 if len(days) >= 165 else 10
    fit = [r for f in days[: -(hold + 5)] for r in read(f)["rows"]]
    cal = [r for f in days[-(hold + 5) : -hold] for r in read(f)["rows"]]
    test = [r for f in days[-hold:] for r in read(f)["rows"]]

    def xy(rows):
        return np.array([r["x"] for r in rows]), np.array([r["y"] for r in rows])

    x, y = xy(fit)
    a, b = xy(cal)
    z, t = xy(test)
    if len(y) < 1000 or min(len(set(y)), len(set(b))) < 2:
        return dict(report, reason="Insufficient training classes or samples")
    scale = StandardScaler().fit(x)
    model = LogisticRegression(C=0.1, max_iter=500).fit(scale.transform(x), y)
    w = model.coef_[0] / scale.scale_
    bias = model.intercept_[0] - w @ scale.mean_
    platt = LogisticRegression().fit((a @ w + bias)[:, None], b)
    w *= platt.coef_[0, 0]
    bias = bias * platt.coef_[0, 0] + platt.intercept_[0]
    p = 1 / (1 + np.exp(-(z @ w + bias)))

    def error(q):
        return float(np.mean((q - t) ** 2))

    chosen = []
    counts = {}
    last = -1e9
    for k, r in enumerate(test):
        d = (r["t"] + 19800000) // 86400000
        if (
            r["setup"]
            and p[k] >= 0.7
            and r["t"] - last >= 300000
            and counts.get(d, 0) < 3
        ):
            chosen.append(k)
            counts[d] = counts.get(d, 0) + 1
            last = r["t"]
    hits = int(t[chosen].sum())
    n = len(chosen)
    report.update(
        weights=[*w, bias],
        brier=error(p),
        baseline=error(y.mean()),
        signals=n,
        hits=hits,
        daysWithSignals=len(counts),
        reason="Candidate only. Independent paper evidence required",
        testStart=days[-hold].parent.name,
    )
    if hold == 120 and n >= 300 and len(counts) == hold:
        byday = {}
        for k in chosen:
            d = (test[k]["t"] + 19800000) // 86400000
            byday.setdefault(d, []).append(t[k])
        pairs = (
            np.array([[sum(row), len(row)] for row in byday.values()])
            .reshape(-1, 5, 2)
            .sum(1)
        )
        boot = pairs[
            np.random.default_rng(73).integers(0, len(pairs), (5000, len(pairs)))
        ].sum(1)
        lower = float(np.quantile(boot[:, 0] / boot[:, 1], 0.05))
        report.update(lower=lower)
        if lower >= 0.7 and error(p) < error(y.mean()):
            report.update(
                approved=True, reason="Eligible for experimental paper filter only"
            )
    return report


def process(root, now):
    hours = jobs.session(now.date())
    if hours and hours[0] <= now.hour * 60 + now.minute < hours[1] + 5:
        return
    for folder in sorted(root.glob("????-??-??")):
        if (folder / "wire.bin").exists() and (folder / "universe.json").exists():
            ticks, digest, n = convert(folder, read(folder / "universe.json")["spot"])
            samples = folder / "samples.jsonl"
            rows = labels(
                (
                    (json.loads(line) for line in samples.open())
                    if samples.exists()
                    else []
                ),
                ticks,
            )
            save(folder / "features.json", dict(rows=rows, sha256=digest, packets=n))
            if read(folder / "features.json")["sha256"] == digest:
                (folder / "wire.bin").unlink()
    completed = sorted(root.glob("????-??-??/features.json"))
    if not completed:
        return
    last = completed[-1].parent
    if not (last / "candidate.json").exists():
        report = train(root)
        latest = read(last / "features.json")["rows"]
        scored = [r for r in latest if r["prob"] is not None]
        observed = [r for r in latest if r["setup"]]
        report.update(
            day=last.name,
            observations=len(latest),
            setups=len(observed),
            correct=sum(r["y"] for r in observed),
            correct15=sum(r["hit15"] for r in observed),
            correct20=sum(r["hit20"] for r in observed),
        )
        if scored:
            loss = float(np.mean([(r["prob"] - r["y"]) ** 2 for r in scored]))
            active = root / "active.json"
            if active.exists():
                base = read(root / read(active)["day"] / "candidate.json")["brier"]
                report.update(
                    sessionBrier=loss,
                    deterioration=bool(loss > base),
                    referenceBrier=base,
                )
        log = last / "ledger.jsonl"
        if log.exists():
            exits = [
                r["event"]
                for r in map(json.loads, log.read_text().splitlines())
                if r["event"]["kind"] == "exit"
            ]
            report.update(
                exits=len(exits),
                wins=sum(v["net"] > 0 for v in exits),
                net=sum(v["net"] for v in exits),
            )
        save(last / "candidate.json", report)
    for f in completed:
        day = dt.date.fromisoformat(f.parent.name)
        age = sum(
            bool(jobs.session(day + dt.timedelta(days=i)))
            for i in range(1, (now.date() - day).days + 1)
        )
        if age >= 3 and not (f.parent / "wire.bin").exists():
            for name in ("wire.parquet", "samples.jsonl"):
                (f.parent / name).unlink(missing_ok=True)
