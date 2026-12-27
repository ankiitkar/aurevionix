# Aurevionix multi-timeframe update

## Existing Windows installation
Stop the app. Back up your source and ai-engine/store. Use the Update archive if you already have Aurevionix Research. Its directories are relative to the project root (where Start-Research.ps1 lives). Merge backend, frontend and ai-engine there. Compare changed files before overwriting local customizations. Keep backend/.env, ai-engine/.env, .venv, store and node_modules. There are no new Prisma migrations or Node dependencies. The only new Python dependency is tzdata for Windows time zone conversions.

    Set-Location C:\ankit\aurevionix
    .\ai-engine\.venv\Scripts\python.exe -m pip install tzdata
    .\Start-Research.ps1

If the PowerShell launcher is unavailable, run .\ai-engine\.venv\Scripts\python.exe ai-engine\serve.py and pnpm run dev in separate terminals. Visit http://127.0.0.1:5173. Use admin or both broker view and check permissions. Full installation follows RESEARCH.md. Use one local worker with 2 CPU threads, 6 GiB and GPU 0 initially. Do not expose the service or reuse the data directory across databases.

## First run
1. Research → Datasets. Select a connected broker and type two or more characters. Choose the result, checking exchange, symbol and (for contracts) expiry. Kite uses its current instrument master and Upstox uses instrument search. Current symbols cannot reconstruct delisted/expired history. Search and the quote preview do not check historical entitlement. The UI defaults to 90 days; the end date is exclusive in IST.
2. Collect real 1-minute candles for a short period first, ideally several completed weeks. You need at least 400 bars. Do not approve storage unless permitted. Choose CSV for licensed files. Optional related collection downloads NIFTY 50, SENSEX and India VIX except the primary. These remain distinct datasets. Related imports are sequential and may fail independently. Keep the page open during downloads. See Progress for validation. Long intervals can be holidays or missing observations. The extension option appends later dates to a new snapshot after the last recorded session. It assumes the last day was complete, does not repair inner gaps and does not change existing models.
3. Add a matching chain using the options instructions below. AI training requires it by default. For a deliberate experiment with candles alone clear Require matching option data. When a matching chain exists the page attaches it automatically. If several overlap choose the desired version. Selecting a candle dataset fills its date range. Use the related selection button or select context manually. Context must be known at the timestamp in the file. Do not use revised series backdated to their original dates.
4. Leave Combine completed intervals checked. 1, 3, 5 and 15 minutes are always included in combined mode. Defaults also request 10, 30, 60, 120, 240, 1440, 10080 and 43200. You may request up to 24 widths including custom whole minutes 1–375. The last three special codes represent a regular day, calendar week and calendar month. Entering 3m or 15m as the original import only enables single-interval training. Older daily files cannot produce minute bars.
5. Auto evaluates Ridge, LightGBM and XGBoost using three expanding validation windows and the configured number of trials per model. The lowest validation MAE wins. Only the selected estimator is fitted for the reserved test. The model report includes the ranking, completed candle counts, chain usage, feature list and univariate training F scores. F scores describe association, not proof of predictability. Reports retain independent model IDs for NIFTY, SENSEX and other symbols. Models are not incrementally pooled or retrained unless requested.
6. Review the capital, per-side costs and trial count. Queue research runs training → strategy search → held-out test. Uncheck automatic search for training only. Progress shows individual stages, elapsed time and a rough projected finish once progress is measurable. Estimates exclude queued time, subsequent jobs and other imports. Estimates can change, especially for GPU workloads or the first run. Prior completed model times appear in seconds under Models. You can queue a second instrument while a first job runs. Jobs can interleave at stage boundaries. Cancel pending or running jobs separately. Leaving the app open is required for downloads; once queued the Python service must keep running.
7. Use Library, Comparison and Analytics to inspect results, including breakdown by entry hour and exit reason. Results are hypothetical long-only trades in whole underlying units. The options and futures features supply context. Contract execution, expiry settlement, short positions, trading accounts and portfolio execution are outside this build. Reusing the final 20% to choose among models contaminates the holdout. A no-trade validation fold may reject all candidates.

## Data conventions
One-minute candle timestamps identify bar starts. The combined model predicts at the base candle close. Completed intervals use 09:15–15:30 Asia/Kolkata only. Off-session observations are excluded and counted. The code skips incomplete intraday buckets and incomplete calendar periods at dataset edges. Week/month calculations use observed sessions; missing whole sessions are not detectable without an exchange calendar. There is no automatic adjustment for splits, survivorship or special exchange sessions. Undersampled monthly features may be unavailable. See Models → Details → coverage. The feature schema records widths, session and warm-up. Reproduce these semantics for offline predictions.

## Options
Kite credentials alone do not unlock historical expired chains. Use licensed archives or an entitled Upstox connection. Upstox Plus expired history is a separate optional import. Select the underlying, select the expired option checkbox, and try a single completed expiry week. It fetches the available nearest expiry over each date segment and enumerates returned CE and PE contracts, one history request per contract with pacing. Verify the broker's current plan, available expiries, limits and API token scope. Some options may have no traded candles. This is a reconstruction of traded bars, never a complete tick order book. Missing contracts, absent strikes and exchange holidays can distort PCR and strike rankings. Large imports may take hours. The browser must stay open. A failed archive download must be restarted. Archive requests use 1-minute candles, with availability set at bar close. The connector cannot infer buy aggressors from historical OHLC.

CSV option history: use the underlying instrument ID exactly, category chain, timestamps including timezone and already-known information, one row per timestamp, expiry, side and strike. Required header:

    timestamp,strike,expiry,side,premium,oi

Optional additional columns, omit unavailable fields entirely:

    volume,bid,ask,iv,delta,gamma,theta,vega,rho,buy_volume,sell_volume

Use CE/PE, ISO expiry dates, non-negative interval volume (not cumulative), and genuine aggressor-classified volumes only. Quote and flow pairs must be supplied together. Datasets → Details lists top strikes by summed volume or actual aggressive buy volume when present. The nearest two-sided observed expiry at each timestamp supplies total call/put OI, changes, PCR, top strikes, premiums and optional IV/Greeks, spreads, volume and signed flow. Only snapshots strictly earlier than the base timestamp and at most 15 minutes old are matched. Missing observations carry availability flags. Matching is not a completeness guarantee. Model Details reports train and test coverage separately. Futures, macro, depth and event inputs still use explicit imports. No external news scraping or universal order-book feed is included.

## Testing
From ai-engine run .\.venv\Scripts\python.exe -m pytest -q. From backend run node --import tsx checks/instruments.ts. These tests use isolated fixtures, not real market performance. Broker feeds, CUDA and paid archive permissions must be checked on the target installation.

API references:
https://kite.trade/docs/connect/v3/market-quotes/
https://upstox.com/developer/api-documentation/instrument-search/
https://upstox.com/developer/api-documentation/get-expiries/
https://upstox.com/developer/api-documentation/get-expired-option-contracts/
https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/
