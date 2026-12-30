# Aurevionix V2 · paper desk

This is a separate, single-user, loopback-only Windows project. It records a live Kite feed and simulates option purchases. There is no real order submission, live order switch, user-management service or Node runtime. Do not expose this app on a network or use it on a shared machine.

## First start

1. Keep your previous directory and training store intact. Extract this entire ZIP to a short new path, for example C:\ankit\avx-v2. Open the extracted aurevionix folder containing Start.cmd.
2. Install 64-bit Python 3.12 with the Windows py launcher, Rust stable via rustup, and Visual Studio Build Tools with Desktop development with C++ and the Windows SDK. Use a current stable Rust toolchain. Allow space for dependencies and market recordings. Keep Windows time synchronized.
3. In the Kite Connect developer console set the redirect URL to http://127.0.0.1:5173/ including the trailing slash. The prior app may require its old redirect URL if you switch back. Use an app with live quotes, historical data and the relevant exchange segments enabled.
4. Copy backend\.env.example to backend\.env. Enter KITE_API_KEY and KITE_API_SECRET locally. KITE_USER_ID can restrict the account. The old encrypted broker connection does not migrate. Keep the file private. No access token belongs in it.
5. Stop the old server to free port 5173. Run this from PowerShell in the new folder.

    .\Start.cmd

The launcher creates ai-engine\.venv, installs packages on the first run, compiles locked Rust dependencies, checks the native library, serves the packaged React UI and opens the browser. The first start needs internet access. Use http://127.0.0.1:5173/ exactly. Keep the terminal open. No separate pnpm, Prisma, Docker or database command is required for local mode.

## First session

- Click Connect Zerodha and complete Kite login. The app exchanges the request token and keeps the access token in memory for this process. Reconnect when your session expires or after restarting.
- Open Trading and select NIFTY 50 or SENSEX. One underlying streams at a time. The second index provides completed-candle context. Confirm rights only if your agreement permits recording and processing. Start recording only, ideally before the regular open. The start window is 09:00–15:30 IST on regular trading days. Closed-market quotes are insufficient.
- Wait for the connection, a fresh spot quote, futures depth, both sides of the chain and completed candle context. The historical warm-up fetches the previous 130 calendar days and requires 60 complete shared sessions. Chart context refreshes once each minute. A late or missing candle blocks new entries. Initial warm-up may take several minutes.
- To simulate, stop recording, wait for Stopped, check capital and costs, enable experimental paper entries and start paper trading. Recording continues during simulation. The default rules are unvalidated and may trade even if an old historical model failed. Leaving paper disabled prevents new entries. One index can have entries per day. The daily cap of 1–3 is a maximum. Zero entries is a valid result.
- Stop entries allows an open position to finish. Exit at available bid requests a simulated exit and disables new entries. A fresh underlying and adequate displayed bid are required. Do not shut down until flat. The same day's journal restores positions, counts and stops on restart. Restore today's settings before restarting. There is no invented closing fill for an outage. An unresolved prior-day position blocks new paper entries pending offline reconciliation.
- Check Trade journal for contract, expiry, quantity, entry and exit premium, times, decision evidence, gross and net P&L and exit reason. Times are computer receipt times shown in IST. Daily drawdown uses realized P&L. These simulations do not model queue position, partial fills or real order acknowledgement.
- Leave the app running after 15:35 IST for recording review and optional 15:50 historical retraining. Open Daily learning. Switch approved filters or restore the rule baseline only with the feed stopped outside market hours. The historical Candle AI activation and the live paper filter are separate.

## Historical research

Open Candle AI, select one index and dates with at least 100 shared complete sessions, confirm rights and select Train AI. A full minute history may take considerable time and memory. Check Progress and then Candle AI → Learning history & versions → Inspect. Repeat separately for the other index. A directory of newly fitted models is not included. Older jobs are not imported automatically. The optional reference selector uses a completed single-index model's primary five-minute forecasts as a directional feature. It does not approve the model. Choose Candle and rule context to collect without a fitted model.

The 61 TA-Lib detectors run over closed 1, 3, 5, 10, 15, 30, 60 minute and daily bars. The 494-entry catalogue includes unsupported and data-dependent concepts. See Strategy coverage for the actual evaluated subset. During streaming, deterministic five-minute strategy votes and multi-frame pattern balances are research features. They are not 494 independently validated live strategies. See MASTER_AI.md and DAILY-EVIDENCE.md for research definitions. Optional external history is user-supplied. There is no automatic sentiment, news, breadth or historical expired-options feed.

## Entry and exit rules

Rust subscribes to the selected index, nearest dated future and nearest listed expiry's CE and PE contracts using the daily instrument file. It parses full WebSocket frames into RAM. The scanner requires recent quotes, positive volume and OI, three valid strikes per side within 1.2% of spot, a positive volume increment, at least one lot of displayed liquidity on each side and a spread no wider than 1.2% of ask. Ranking uses spread, distance from spot, displayed imbalance and volume. OI concentrations above and below the index are tentative resistance and support. Depth and last traded price give a pressure proxy. Neither OI nor volume identifies actual buyer intent. IV, delta, gamma, theta and vega are diagnostic zero-rate Black approximations using same-strike parity and midpoint premiums. They can be missing or inaccurate.

Entries require aligned recent movement of at least three index points over the rolling 20–30 second window, a directional chain pressure difference above 0.1, supporting futures and option depth, at least ten points of room, trend, momentum and candle/rule checks. A selected reference can veto a conflicting direction. Approved filters additionally require a score of 0.70. The desk waits five minutes after opening and after exits, blocks entries in the final 20 minutes and holds one position at a time.

Premium allocation caps the simulated spend as a fraction of capital. Quantity is rounded down to whole lots and limited by cash and visible liquidity. Entry uses ask plus one tick, exit uses bid minus one tick. Net P&L subtracts configurable fixed and basis-point charges per side. Defaults are illustrative estimates. Set them for your account. Daily loss stop is a trigger, not a guaranteed loss bound. The trade exits on a ten-point adverse index move, timeout at ten minutes before trailing starts, daily loss trigger or session exit from 15:20. After a ten-point favorable move, the stop follows five points behind the best index price for either direction. Index points do not equal option profit.

## Recording and evaluation

The Rust stream writes received binary messages and local millisecond timestamps asynchronously. This is what Kite delivered for subscribed instruments. It cannot recover intervening exchange events, disconnected periods or the full exchange book. Feed age includes timestamp granularity and clock skew. Local p99 measures parsing and processing per received frame over the latest reporting interval. Neither this metric nor a benchmark guarantees sub-millisecond end-to-end latency.

Raw recordings and samples live under ai-engine/store/1/stream/{nifty,sensex}/YYYY-MM-DD. After close, Python checks the Parquet packet count and payload hash, saves sampled features and replaces wire.bin with compressed wire.parquet. Raw Parquet and sampled quote logs expire after three subsequent trading sessions during housekeeping. Interrupted files are retained for review. Keep free disk space available. Derived training rows, model versions, entry evidence, limits and ledger.jsonl persist. Back up the store. The calendar uses the joint NSE/BSE holiday library and optional ai-engine/sessions.json date overrides, with null for a closure and [555,930] for a regular session. Special hours are excluded from paper operation.

Recorded candidate labels use the subsequent received index path for five minutes, checking 10, 15 and 20 points before a ten-point stop. Gapped or unfinished windows are excluded. Observations are sampled and can overlap. Open-position periods are not scored for further entries. The separate stream model fits a standardized logistic classifier for the 10-point target and calibrates on five subsequent sessions. At least 40 usable days and sufficient samples are required for research. Before 165 usable sessions the test covers 10 sessions and approval is unavailable. Thereafter a 120-session chronological test requires at least 300 filtered observations, daily coverage, a one-sided block bootstrap lower bound of 70% and improvement over the constant baseline. This evaluates index targets on sampled candidates. It cannot validate options profitability. Rolling tests reuse data. Retain independent future sessions for confirmation. Neither accuracy nor daily trade frequency is guaranteed. No automatic switch to a new model occurs.

## Storage and development

The local journal is authoritative. Optionally set REDIS_URL for a ten-second status cache and DATABASE_URL for a PostgreSQL mirror. Start those services yourself if configured. On connection the mirror creates avx_v2_events in the public schema if absent. It appends events by symbol, day and sequence. Use a dedicated database for this installation. There is no destructive migration. Redis outages do not block entries. PostgreSQL errors leave the local journal intact. The app is single-user and does not separate multiple broker accounts. Use KITE_USER_ID to pin your account.

The actual stream, selection, sizing, stops and paper fills run in trading-engine/src/bin/stream.rs. Python handles the local HTTP interface, Kite login and history, minute features, optional prior-model inference, persistence and after-close fitting. The default launcher runs ai-engine/local.py. The previous research service and compatibility modules remain for tests. Do not separately start serve.py. No training jobs start during normal market hours. An unfinished historical worker is stopped when the market opens.

After first startup run these checks from the project root with the application stopped.

    cargo test --release --locked --manifest-path trading-engine\Cargo.toml
    .\ai-engine\.venv\Scripts\python.exe .\ai-engine\check_local.py
    Set-Location ai-engine
    .\.venv\Scripts\python.exe -m pytest -q

The tests use synthetic fixtures including a local WebSocket. For UI development only, run pnpm install --frozen-lockfile and pnpm run build inside frontend. Restart the app to use the rebuilt bundle. No live order path is included.
