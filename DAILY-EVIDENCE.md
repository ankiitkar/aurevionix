# Historical research reference only

See README.md for V2 setup. Legacy Watch rows are historical diagnostics. The stream uses its own option measurements and the selected historical core model.
## Run

Connect your data account. Select one index, a date range with at least 100 complete shared sessions, and a daily cap of 3. Confirm research rights only if granted. Train AI. Open the completed result, Daily opportunities, Daily model comparison, then Where did forecasts succeed or fail? Filter by Qualified. Check coverage, hit rate, sample size, lower bound, and Brier score in each window. A smaller Brier score than the historical baseline means less squared probability error over all evaluated minutes. Both index series are still required. Train separately for the other index.

The previous two-stage model is refitted as a benchmark. The two new candidates estimate each direction independently using logistic regression or shallow boosted trees. Each uses the existing historical cohorts and a calibration period. Development selection compares seven target/horizon pairs before each test, prioritising the daily gate and improvement over training frequencies. Each row may have a different event definition. Raw scores across different events cannot establish superiority. Group diagnostics are descriptive and repeated across factors. Small samples and repeatedly inspected periods cannot establish future performance. Reserve genuinely new sessions and record forward Watch results with frozen settings.

A hit means the index touched the target before the stop within the horizon. Same-minute ties and timeouts count as misses. Qualified forecasts assume entry at the next open. Watch uses the following full minute to match the observation desk. Its displayed probability is still for immediate entry. Scheduled Watch fallbacks never trigger orders. Legacy Watch replay keeps old timing. Index points and gross trailing simulations exclude option fills, spreads, fees, slippage and taxes. No live order integration is added. Leave trading disabled during research.

## Optional timestamped context

No CSV is needed for the default index-only run. If authorised snapshots are available, place them under ai-engine/store/<numeric user ID>/context/ (or AVX_DATA/<numeric user ID>/context/). Use nifty50.csv or sensex.csv. Keep the historical file unchanged for verification. To disable it for a subsequent run, move it out of this directory first. Live observation and paper entry for a model using these features require a separate nifty50.live.csv or sensex.live.csv updated by your data provider or local feed writer, with identical columns. Publish atomically. The live file can contain just the most recent timestamp available by the decision boundary. This update does not purchase, collect or infer these external series from spot candles.

Required column available_at is the actual time the complete snapshot was first knowable, e.g. 2026-12-29T09:20:00+05:30. Use whole seconds with timezone and strictly increasing unique rows. Provide at least one numeric feature below. Supply each evaluated minute with a snapshot at or before its close and less than 60 seconds old. Include the session from 09:16 through 15:20 IST on every regular day. Do not backdate revisions, use candle open stamps for completed bars, carry stale data forward or use end-of-day values intraday. Missing or stale required snapshots block evaluation. Preserve the same definitions and units in historical and live data.

- vix, iv (percentage points), futures_basis (future minus spot), futures_oi (contracts)
- call_oi, put_oi, call_volume, put_volume, call_premium, put_premium (consistent strike and expiry policy, contract counts and premium points)
- bid_size, ask_size, spread (same instrument and depth convention, spread in price points)
- advances, declines (point-in-time constituent counts), sentiment (signed score)

Paired inputs add normalised differences for depth, breadth, open interest and volume. OI and volume do not identify who initiated a trade. Source quality, expiries, alignment, vendor permissions and revision history must be verified independently. These files are user-managed and retained. Only boosted candidates use them. The comparison lists the input columns included, not their predictive importance.

## Local tests

From the project directory in PowerShell after setup

    Set-Location .\ai-engine
    .\.venv\Scripts\python.exe -m pytest -q test_evidence.py test_opportunity.py test_paper.py test_context_model.py test_specialists.py test_verification.py

Synthetic tests exercise code and timing only. Use a separate out-of-sample period and paper observation before drawing conclusions about accuracy or frequency.
