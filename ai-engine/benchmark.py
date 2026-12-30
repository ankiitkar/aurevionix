"""Time the Rust score bridge, directional gate and trailing calculation only."""

import time
import numpy as np
from points import native, score, choose


def run():
    rng = np.random.default_rng(42)
    x = rng.normal(size=640)
    w = rng.normal(size=(24, 641))
    core = native()
    values = []
    for i in range(10500):
        start = time.perf_counter_ns()
        q = score(x, w)
        choose(q)
        core.stop_level(25000, 25020, 1, 10)
        if i >= 500:
            values.append((time.perf_counter_ns() - start) / 1e6)
    print(
        "Synthetic, 640 features, 24 forecasts plus stop · p50/p95/p99 milliseconds",
        np.percentile(values, [50, 95, 99]),
    )


if __name__ == "__main__":
    run()
