"""Replay held-out signals using the original minute bars in memory."""
import os
import subprocess
from pathlib import Path
import numpy as np
from engine import read, save
from market import check


def simulate(folder, minutes, bars, cfg):
    binary = Path(__file__).resolve().parents[1] / "trading-engine" / "target" / "release" / ("avx-replay.exe" if os.name == "nt" else "avx-replay")
    check(binary.is_file(), "Build trading-engine with cargo build --release")
    cost = 2 * sum(cfg[k] for k in ("brokerage", "tax", "fees", "slip"))
    requests = []
    for signal in read(folder / "decisions.json"):
        if signal["signal"] == "WAIT":
            continue
        minute = signal["minute"]
        i = int(np.searchsorted(minutes, minute))
        check(i >= 15 and i+15 <= len(minutes) and minutes[i] == minute and minutes[i+14] == minute+14, "Incomplete execution window")
        window = bars[i-15:i]
        risk = max(2 * np.mean(window[:,1]-window[:,2]), bars[i-1,3]*0.0005)
        direction = {"LONG":1, "SHORT":-1}[signal["signal"]]
        requests.append(" ".join(map(str,[minute,direction,risk,*bars[i:i+15].ravel()])))
    process = subprocess.run([str(binary),str(cfg["calls"]),str(cfg["lossPct"]),str(cost)],
        input="\n".join(requests), capture_output=True, text=True, timeout=120)
    check(process.returncode == 0, "Rust replay rejected the execution window")
    ledger = []
    for line in process.stdout.splitlines():
        minute, exit_minute, side, entry, price, reason, size, net, daily = line.split()
        ledger.append(dict(minute=int(minute), exitBarIST=str((int(exit_minute)+330)%1440//60).zfill(2)+":"+str((int(exit_minute)+330)%60).zfill(2),
            side="LONG" if side=="1" else "SHORT", entry=float(entry), exit=float(price),
            reason=reason, allocationPct=float(size)*100, netPct=float(net), dayPct=float(daily)))
    save(folder / "execution.json", ledger)
    returns = np.array([r["netPct"] for r in ledger])
    curve = np.cumsum(np.r_[0.,returns])
    losses = -returns[returns<0].sum()
    return dict(trades=len(ledger), winPct=float(np.mean(returns>0)*100) if ledger else None,
        netPct=float(curve[-1]), maxDrawdownPct=float(np.max(np.maximum.accumulate(curve)-curve)),
        expectancyPct=float(returns.mean()) if ledger else None,
        profitFactor=float(returns[returns>0].sum()/losses) if losses else None)
