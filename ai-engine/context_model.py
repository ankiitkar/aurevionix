"""Historical cohorts, development-only selection and native model persistence."""

import numpy as np
import specialists
from sklearn.linear_model import LogisticRegression
from scipy.special import expit
from market import check

MIN_MATCHES = 80
MAX_TREE_ROWS = 120000
FAMILIES = ("LightGBM", "XGBoost", "CatBoost")


def enrich(data, t, b, peer):
    from candle_study import aggregate
    from master_rules import rules

    for n in (1, 5, 15, 30):
        for k in ("volatility", "momentum", "trend"):
            x = data[f"{n}.{k}"]
            data[f"{n}.change.{k}"] = x - np.roll(x, n)
            data[f"{n}.change.{k}"][:n] = np.nan
    stamp, bars = aggregate(t, b, 5)
    other = aggregate(t, peer, 5)[1]
    votes, _ = rules(stamp, bars, other[:, 3], 5)
    idx = np.searchsorted(stamp, t + 1, side="right") - 1
    for family in sorted(set(k.split(".")[0] for k in votes)):
        members = [v for k, v in votes.items() if k.split(".")[0] == family]
        for sign in (-1, 1):
            count = sum((v == sign).astype(np.int16) for v in members)
            data[f"master.{family}.{sign}"] = np.where(idx >= 0, count[idx], 0).astype(
                "i2"
            )
    for n in (1, 5, 15):
        patterns = [v for k, v in data.items() if k.startswith(f"{n}.CDL")]
        data[f"{n}.patternBalance"] = np.sum(patterns, axis=0, dtype=np.int16)


def bucket(data, rows, median):
    def get(k):
        return data[k][rows]

    return (
        (
            (
                (
                    (
                        (get("15.trend").astype(int) + 1) * 3
                        + get("5.trend").astype(int)
                        + 1
                    )
                    * 2
                    + (get("1.volatility") > median)
                )
                * 2
                + (get("1.change.volatility") > 0)
            )
            * 2
            + (get("1.change.momentum") > 0)
        )
        * 3
        + np.sign(get("1.patternBalance")).astype(int)
        + 1
    )


def history(data, rows, y, end):
    median = float(np.median(data["1.volatility"][rows[:end]]))
    ids = bucket(data, rows[:end], median)
    counts = np.bincount(ids, minlength=216)
    hits = np.zeros((216, y.shape[1]), dtype=int)
    np.add.at(hits, ids, y[:end].astype(int))
    return dict(
        median=median, counts=counts.tolist(), hits=hits.tolist(), minimum=MIN_MATCHES
    )


def lookup(data, rows, book):
    ids = bucket(data, rows, book["median"])
    count = np.asarray(book["counts"])[ids]
    rates = np.asarray(book["hits"])[ids] / np.maximum(count[:, None], 1)
    return ids, count, rates


def train_pair(name, x, y, cpu):
    from lightgbm import LGBMClassifier
    from xgboost import XGBClassifier
    from catboost import CatBoostClassifier

    def create():
        opts = dict(n_estimators=55, max_depth=4, learning_rate=0.08, random_state=42)
        if name == "LightGBM":
            return LGBMClassifier(
                **opts, n_jobs=cpu, verbosity=-1, num_leaves=12, min_child_samples=60
            )
        if name == "XGBoost":
            return XGBClassifier(**opts, n_jobs=cpu, tree_method="hist")
        return CatBoostClassifier(
            **opts, thread_count=cpu, verbose=False, allow_writing_files=False
        )

    return [create().fit(x, y[:, i]) for i in range(2)]


def predict_pair(name, models, x, cpu):
    if name == "LightGBM":
        return np.column_stack(
            [getattr(m, "booster_", m).predict(x, num_threads=cpu) for m in models]
        )
    return np.column_stack(
        [
            (
                m.predict_proba(x, thread_count=cpu)
                if name == "CatBoost"
                else m.predict_proba(x)
            )[:, 1]
            for m in models
        ]
    )


def persist(folder, name, models):
    for i, m in enumerate(models):
        path = str(folder / f"direction{i}.model.json")
        if name == "LightGBM":
            m.booster_.save_model(path)
        elif name == "CatBoost":
            m.save_model(path, format="json")
        else:
            m.save_model(path)


def restore(folder, name):
    import lightgbm, xgboost, catboost

    pair = []
    for i in range(2):
        path = str(folder / f"direction{i}.model.json")
        if name == "LightGBM":
            m = lightgbm.Booster(model_file=path)
        elif name == "CatBoost":
            m = catboost.CatBoostClassifier()
            m.load_model(path, format="json")
        else:
            m = xgboost.XGBClassifier(n_jobs=1)
            m.load_model(path)
        pair.append(m)
    return pair


def compact(data, keys, rows):
    return np.column_stack([data[k][rows] for k in keys]).astype("f")


def compare(data, rows, y, end, mid, cal, test, primary, q, cpu, folder, stack=None):
    keys = [k for k in data if ".CDL" not in k]
    book = history(data, rows, y, end)
    ids, count, rates = lookup(data, rows[end:test], book)
    a, z = mid - end, cal - end
    target = y[mid:cal][:, primary]
    ref = rates[:, primary]
    eligible = count >= MIN_MATCHES
    candidates = {}

    def add(name, raw, pair=None, scale=None):
        combined = np.where(eligible[:, None], 0.8 * raw + 0.2 * ref, raw)
        candidates[name] = (
            float(np.mean((combined[a:z] - target) ** 2)),
            combined,
            pair,
            scale,
        )

    add("Ridge", q[:, primary])
    ix = np.linspace(0, end - 1, min(end, MAX_TREE_ROWS), dtype=int)
    x = compact(data, keys, rows[ix])
    labels = y[ix][:, primary]
    if all(np.ptp(col) > 0 for col in labels.T):
        for family in FAMILIES:
            pair = train_pair(family, x, labels, cpu)
            raw = np.vstack(
                [
                    predict_pair(
                        family,
                        pair,
                        compact(data, keys, rows[k : min(k + 16384, test)]),
                        cpu,
                    )
                    for k in range(end, test, 16384)
                ]
            )
            scale = []
            for j, k in enumerate(primary):
                actual = y[end:mid, k]
                if np.ptp(actual) == 0:
                    scale.append(
                        [
                            0.0,
                            float(
                                np.log(
                                    (actual.sum() + 1)
                                    / (len(actual) - actual.sum() + 1)
                                )
                            ),
                        ]
                    )
                else:
                    lr = LogisticRegression(C=10).fit(raw[:a, j, None], actual)
                    scale.append([float(lr.coef_[0, 0]), float(lr.intercept_[0])])
            scale = np.asarray(scale)
            add(family, expit(raw * scale[:, 0] + scale[:, 1]), pair, scale.tolist())
    if stack is not None:
        add(specialists.NAME, specialists.infer(data, rows[end:test], stack))
    name = min(candidates, key=lambda k: candidates[k][0])
    _, selected, pair, scale = candidates[name]
    if folder is not None and pair:
        persist(folder, name, pair)
        restored = predict_pair(name, restore(folder, name), x[:20], 1)
        check(
            np.allclose(restored, predict_pair(name, pair, x[:20], cpu), atol=1e-6),
            "Saved model parity failed",
        )
    q[:, primary] = selected
    meta = dict(name=name, keys=keys, scale=scale, book=book)
    if stack is not None:
        meta["stack"] = stack
    return meta, ids, count, ref, {k: v[0] for k, v in candidates.items()}


def decision(p, policy, count, minimum):
    if count < minimum:
        return 0, "Too few historical matches"
    if max(p) < policy[0]:
        return 0, "Below probability threshold"
    if abs(p[0] - p[1]) < policy[1]:
        return 0, "Conflicting directions"
    return (1 if p[0] > p[1] else -1), "Directional signal"


def live(folder, data, meta, q, primary):
    c = meta["context"]
    ids, count, rates = lookup(data, [-1], c["book"])
    if c["name"] == specialists.NAME:
        q[primary] = specialists.infer(data, [-1], c["stack"])[0]
    elif c["name"] != "Ridge":
        raw = predict_pair(
            c["name"], restore(folder, c["name"]), compact(data, c["keys"], [-1]), 1
        )[0]
        scale = np.asarray(c["scale"])
        q[primary] = expit(raw * scale[:, 0] + scale[:, 1])
    if count[0] >= c["book"]["minimum"]:
        q[primary] = 0.8 * q[primary] + 0.2 * rates[0, primary]
    check(np.isfinite(q).all(), "Non-finite forecast")
    side, reason = decision(q[primary], c["policy"], count[0], c["book"]["minimum"])
    return (
        side,
        reason,
        dict(
            model=c["name"],
            matches=int(count[0]),
            upPct=100 * rates[0, primary[0]],
            downPct=100 * rates[0, primary[1]],
            thresholdPct=100 * c["policy"][0],
            leadPct=100 * c["policy"][1],
            bucket=int(ids[0]),
        ),
    )


def forward_review(folder, data, rows, y, primary, cpu):
    """Replay the frozen model on completed minutes after the previous data end."""
    from engine import read

    model = read(folder / "pointModel.json")
    if model.get("schema") != 3 or not len(rows):
        return []
    c = model["context"]
    ids, counts, rates = lookup(data, rows, c["book"])
    if c["name"] == specialists.NAME:
        raw = specialists.infer(data, rows, c["stack"])
    elif c["name"] == "Ridge":
        w = np.asarray(model["weights"])[primary]
        raw = np.vstack(
            [
                expit(
                    compact(data, model["features"], rows[i : i + 2048]).astype(float)
                    @ w[:, :-1].T
                    + w[:, -1]
                )
                for i in range(0, len(rows), 2048)
            ]
        )
    else:
        pair = restore(folder, c["name"])
        scale = np.asarray(c["scale"])
        raw = np.vstack(
            [
                expit(
                    predict_pair(
                        c["name"],
                        pair,
                        compact(data, c["keys"], rows[i : i + 8192]),
                        cpu,
                    )
                    * scale[:, 0]
                    + scale[:, 1]
                )
                for i in range(0, len(rows), 8192)
            ]
        )
    valid = counts >= c["book"]["minimum"]
    raw[valid] = 0.8 * raw[valid] + 0.2 * rates[valid][:, primary]
    check(np.isfinite(raw).all(), "Invalid forward probabilities")
    return [
        dict(
            model=c["name"],
            direction=side,
            minutes=len(rows),
            meanForecastPct=100 * raw[:, j].mean(),
            observedPct=100 * y[:, k].mean(),
            brier=np.mean((raw[:, j] - y[:, k]) ** 2),
        )
        for j, (side, k) in enumerate(zip(("Up", "Down"), primary))
    ]
