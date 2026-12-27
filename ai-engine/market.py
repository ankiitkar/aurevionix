import os, datetime as dt
import duckdb
import polars as pl

FIELDS = {
    "candles": "open high low close volume",
    "live": "price",
    "volume": "volume",
    "sessions": "session",
    "volatility": "volatility",
    "weights": "member weight",
    "india_vix": "price",
    "futures": "price volume oi expiry",
    "options": "premium strike expiry side",
    "quotes": "bid ask",
    "costs": "brokerage tax fees slippage",
    "contracts": "contract expiry",
    "depth": "bid_size ask_size",
    "ticks": "price size",
    "chain": "strike expiry side premium oi",
    "iv": "iv",
    "greeks": "delta gamma theta vega rho",
    "pcr": "ratio",
    "breadth": "advances declines",
    "news": "text",
    "rbi": "text",
    "calendar": "text",
    "global": "price",
    "usdinr": "price",
    "crude": "price",
    "flows": "fii dii",
}
TEXT = {"member", "side", "contract", "text", "session", "expiry"}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def connection(cfg):
    return duckdb.connect(
        config={
            "threads": cfg["cpu"],
            "memory_limit": str(cfg["ram"] * 400) + "MB",
            "preserve_insertion_order": False,
        }
    )


def ingest(path, cfg, progress):
    c = connection(cfg)
    fields = FIELDS[cfg["category"]].split()
    data = path / "source.csv"
    progress(10, "Checking source")
    c.read_csv(str(data), header=True, all_varchar=True).create_view("raw")
    cols = [x[0] for x in c.execute("describe raw").fetchall()]
    check(
        set(["timestamp", *fields]) <= set(cols),
        "Required CSV columns: timestamp," + ",".join(fields),
    )
    c.execute("SET TimeZone='UTC'")
    check(
        not c.execute(
            """select count(*) from raw where timestamp is null or not regexp_matches(timestamp,'(Z|[+-][0-9]{2}:?[0-9]{2})$')"""
        ).fetchone()[0],
        "Use ISO timestamps with timezone",
    )
    chain = cfg["category"] == "chain"
    if chain:
        for a, b in [("bid", "ask"), ("buy_volume", "sell_volume")]:
            check((a in cols) == (b in cols), f"Supply both {a} and {b}")
        fields.extend(
            k
            for k in [
                "volume",
                "iv",
                "bid",
                "ask",
                "delta",
                "gamma",
                "theta",
                "vega",
                "rho",
                "buy_volume",
                "sell_volume",
            ]
            if k in cols
        )
    select = ["cast(timestamp as timestamptz) as ts"] + [
        f'"{k}"' if k in TEXT else f'cast("{k}" as double) as "{k}"' for k in fields
    ]
    c.execute("create view bars as select " + ",".join(select) + " from raw")
    if cfg.get("extend"):
        c.read_parquet(str(path.parent / cfg["extend"] / "data.parquet")).create_view(
            "previous"
        )
        c.execute("create view added as select " + ",".join(select) + " from raw")
        check(
            c.execute(
                "select min(ts)>(select max(ts) from previous) from added"
            ).fetchone()[0],
            "Append only later bars. Overlapping timestamps detected.",
        )
        c.execute(
            "create or replace view bars as select * from previous union all select * from added"
        )
    invalid = [
        f'trim("{k}") is null or trim("{k}")=\'\''
        if k in TEXT
        else f'"{k}" is null or not isfinite("{k}")'
        for k in fields
    ]
    if chain:
        invalid.extend(
            [
                "side not in ('CE','PE')",
                "strike<=0",
                "try_cast(expiry as date)<cast(timezone('Asia/Kolkata',ts) as date)",
            ]
        )
        check(
            not c.execute(
                "select 1 from bars group by ts,expiry,strike,side having count(*)>1 limit 1"
            ).fetchone(),
            "Duplicate option contract at timestamp",
        )
        if "buy_volume" in fields:
            invalid.extend(["buy_volume<0", "sell_volume<0"])
    if "expiry" in fields:
        invalid.append("try_cast(expiry as date) is null")
    for k in set(fields) & {
        "volume",
        "size",
        "oi",
        "bid_size",
        "ask_size",
        "iv",
        "premium",
    }:
        invalid.append(f'"{k}"<0')
    if "bid" in fields:
        invalid.append("bid>ask")
    if "close" in fields:
        invalid.append("low<=0 or low>least(open,close) or high<greatest(open,close)")
    check(
        not c.execute(
            "select count(*) from bars where " + " or ".join(invalid)
        ).fetchone()[0],
        "Invalid values, prices or missing fields",
    )
    progress(45, "Sorting and writing Parquet")
    file = path / "data.parquet"
    c.execute(
        "copy (select * from bars order by ts) to ? (format parquet,compression zstd)",
        [str(file)],
    )
    n, start, end = c.execute("select count(*),min(ts),max(ts) from bars").fetchone()
    check(n > 0, "Empty dataset")
    check(
        end <= dt.datetime.now(dt.timezone.utc), "Future observations are not allowed"
    )
    result = dict(rows=n, start=str(start), end=str(end))
    if chain:
        for field in ["volume", "buy_volume"]:
            if field in fields:
                result[field + "Leaders"] = [
                    dict(side=row[0], strike=row[1], expiry=row[2], total=row[3])
                    for row in c.execute(
                        f"select side,strike,expiry,sum({field}) as total from bars group by side,strike,expiry qualify row_number() over(partition by side order by sum({field}) desc,strike)<=5 order by side,total desc"
                    ).fetchall()
                ]
        result.update(
            columns=fields,
            expiries=c.execute("select count(distinct expiry) from bars").fetchone()[0],
        )
    if "close" in fields:
        period = cfg["minutes"] * 60
        duplicates, short, gaps = c.execute(
            "select countif(d=0),countif(d>0 and d<?),countif(d>?) from (select epoch(ts-lag(ts) over(order by ts)) d from bars)",
            [period, period],
        ).fetchone()
        check(not duplicates and not short, "Duplicate or overlapping candles")
        result.update(
            gaps=gaps,
            warning="Long intervals include closures. Verify against exchange calendar.",
        )
    if "text" in fields:
        result["events"] = [
            str(a) + " " + b[:240]
            for a, b in c.execute(
                "select ts,text from bars order by ts desc limit 30"
            ).fetchall()
        ]
    c.close()
    data.unlink()
    return result


def sentiment(path, cfg, progress):
    from transformers import pipeline

    source = path.parent / cfg["dataset"] / "data.parquet"
    model = os.environ["AVX_FINBERT"]
    pipe = pipeline("text-classification", model=model, tokenizer=model, device=-1)
    c = connection(cfg)
    rows = c.execute("select ts,text from read_parquet(?) order by ts", [str(source)])
    total = 0
    while batch := rows.fetchmany(64):
        labels = pipe(
            [v[1] for v in batch], truncation=True, max_length=512, batch_size=4
        )
        scores = [
            {"positive": 1, "negative": -1, "neutral": 0}[r["label"].lower()]
            * r["score"]
            for r in labels
        ]
        pl.DataFrame({"ts": [x[0] for x in batch], "sentiment": scores}).write_parquet(
            path / f"part{total}.parquet"
        )
        total += len(batch)
        progress(50, f"Scored {total} events")
    return dict(rows=total, model="ProsusAI/finbert", license="CC-BY-NC-SA-4.0")
