See [MULTIFRAME.md](MULTIFRAME.md) for the updated search, timeframes, options, worker timing and research queue. It supersedes older scope descriptions below.

# Aurevionix research edition

This local development build combines the routing/bcrypt application and the TypeScript historical viewer. It includes a research workspace. No simulated account, broker order methods or Rust runtime are added. Extract separately. Compare against any newer edits on your PC before merging.

## Windows 11 · PowerShell

Use Node 22, pnpm 10, 64-bit Python 3.12, running PostgreSQL and Redis. Use a path without spaces for optional Julia. Keep your existing private backend/.env, including its vault key, and use WEB_ORIGIN=http://127.0.0.1:5173 for development. Do not copy any sample over an existing .env. Generate a separate service key once locally.

    node -p "require('node:crypto').randomBytes(32).toString('hex')"

Add one RESEARCH_KEY= line in backend/.env with that output. Never put this in Vite settings. Keep API and data folders private. Existing users must have BROKER_VIEW and BROKER_CHECK, or an admin role. These permissions also allow computational jobs. Only grant them to trusted local users. No additional migration or seed is required for an initialized installation. A fresh installation needs the base migration and seed described in README.md.

From the extracted project root run once

    pnpm i --frozen-lockfile
    pnpm run p:gen
    pnpm run p:status
    py -3.12 -m venv ai-engine\.venv
    .\ai-engine\.venv\Scripts\python.exe -m pip install -r ai-engine\requirements.txt

Optional models

    .\ai-engine\.venv\Scripts\python.exe -m pip install -r ai-engine\optional.txt

PySR requires Julia and first-run dependency installation. Use an appropriate CUDA build of PyTorch for your driver if GPU is required. First verify CPU operation. For noncommercial English sentiment only, obtain a licensed local ProsusAI/finbert model and tokenizer directory. Set AVX_FINBERT in ai-engine/.env. Transformers runs offline via serve.py. Review https://huggingface.co/ProsusAI/finbert (CC BY-NC-SA 4.0) and news licensing. No model weights are bundled. Skip optional models if not available. MLflow logging is opt-in with MLFLOW_TRACKING_URI=sqlite:///tracking.db in ai-engine/.env. Restrict tracking access to the local operator. MLflow logs params, summary and report, model artifacts stay in the private workspace. Use ai-engine/.env.example for worker options.

Start both applications

    .\Start-Research.ps1

Or run these in two terminals

    .\ai-engine\.venv\Scripts\python.exe ai-engine\serve.py
    pnpm run dev

Open http://127.0.0.1:5173 and sign in. FastAPI listens on 127.0.0.1:8011. Keep a single service instance. The browser only calls the Node app. Existing Start.cmd does not start Python. Cancel jobs before stopping. Tests from ai-engine use .\.venv\Scripts\python.exe -m pytest -q. Test data are isolated deterministic fixtures and never appear in the application.

## Browser workflow

1. Research → Datasets. Choose a licensed CSV or a connected Kite/Upstox account. Choose symbol and interval. Enter the start and exclusive end dates (IST) for broker imports. Keep this page open while uploading or fetching 28-day blocks. A failed block stops collection. Reduce the date range and retry if history is unavailable. Confirm rights only with a valid licence. CSV dates come from the file. Select the matching candle interval. Kite snapshot is a one-time quote and might be stale.
2. Check Progress and Sources & coverage. Open Details for actual min/max UTC timestamps, row counts and gaps. Check instrument, adjustment policy, trading calendar and completeness yourself. Overlaps and invalid candles fail, no market bars are synthesized. A gap may be a closure or missing data. No automated corporate action, expiry-roll, survivor or exchange holiday correction.
3. Optionally import event publications, open News & events and score them. Event Details lists up to 30 recent texts. Use the time a release became known, never a revised record labelled with an earlier date.
4. AI training → select one candle series, optional aligned context series and event score, date window and model. Begin with Ridge and 1 trial. At least 400 bars required. Check the actual history before assuming 5 or 10 years. A model version is a new immutable job ID. Compare validation MAE in model Details. GRU has an auxiliary three-class return-regime head. PySR uses a bounded sample. Ensemble uses equal Ridge/LightGBM weights only if the blend beats both on an inner chronological window. These are research hypotheses.
5. Strategy builder → select model, capital, costs in basis points per side, trial count. Defaults are illustrative estimates only. Enter your own verified assumptions. Progress shows background jobs and cancellation. Library shows candidate scores. A search with no trades across all validation windows fails rather than claiming success.
6. Backtesting → select one frozen strategy and evaluate. Comparison and Analytics show the final holdout. Select Details to inspect daily equity, monthly/yearly returns and statistics. Reusing the test period to tune models destroys independence. The UI permits repeats and flags this risk. There is no automatic approval or guaranteed profit.

## Provider and data contract

UTF-8 comma-delimited CSV with header timestamp followed by category fields shown under Sources & coverage. Use ISO 8601 with Z or numeric offset. Candles use the interval start. Example header only

    timestamp,open,high,low,close,volume

One instrument per import. Numeric fields must be finite. Supply actual volume, including genuine zero if reported. Do not invent values. Use expiry dates in ISO format and quote news containing commas. Additional columns are discarded. For secondary observations use availability timestamps. Context uses only earlier records within 24 hours, includes missing indicators with zero-encoded unknown features, and requires unique timestamps. Use the chain importer described in MULTIFRAME.md for multi-strike series. Session and contract metadata remain reference datasets. Quotes yield spreads, depth sizes yield imbalance. Non-candle data support import and validation, not full order book replay, automated Greeks, or vendor-specific acquisition for every category. Context features do not replace configured execution costs.

Broker search supports current instruments, subject to each API and segment. Confirm API access, spelling and segment entitlements. Kite terms restrict database creation and permanent storage. Do not archive without permission. Upstox documents minute/hour history from Jan 2022 and daily from Jan 2000, subject to availability. The public URLs below describe scope, not a licence grant.

- https://kite.trade/terms/
- https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/
- https://huggingface.co/ProsusAI/finbert

Tick data, historical order books, expired contracts, point-in-time membership, news and macro vintages can require paid feeds. No redistributable market data is bundled. The app cannot establish rights. Do not share a personal feed across users.

## Evaluation and portability

Each sample uses a completed candle. Features include past returns, volatility, relative range and log-volume differences. The target is the next open to following open percentage return. First 60 bars warm up features. Three expanding walk-forward folds span approximately 50–80% of remaining bars. Two labels are purged before each validation boundary. Optuna selects model complexity using validation MAE. The final estimator fits the first 80% less purged labels. Reserved predictions are persisted locally. Search consumes only validation forecasts and optimizes average return minus drawdown and fold dispersion. Vectorized one-bar screening is diagnostic. Event simulation is authoritative. Stop, target, signal direction, entry/exit thresholds, hold and allocation are searched. These are long-only single-series rules. Index levels represent hypothetical whole units, not tradable futures or options. No lot/roll model, liquidity constraints, financing, shorts or exchange tariff engine. Holding overnight is possible.

Fills use the next open after a signal, adverse slippage, proportional costs on both sides, gap-aware stops, conservative stop-first ties, final close liquidation and close-marked drawdown. Gross excludes fees but includes slippage. Wins use net P&L. Flat trades remain in the denominator. Sharpe and Sortino use daily returns, zero hurdle and 252 sessions. Undefined ratios display a dash. Monthly/yearly returns compound from prior period equity. Trade records are arrays of entry time, exit time, quantity, entry fill, exit fill, gross, net and reason.

PostgreSQL/Prisma and Redis retain existing login, session and broker functions. Research storage is local per user ID under ai-engine/store/<user>/<version>/ with Parquet, JSON config, state, results, model files and trades. Back up separately. Use a distinct store for each database, never reuse IDs between installations. File access is private by application convention, not OS sandboxing. Do not load untrusted model files. There is no distributed queue or PostgreSQL research catalogue. Interrupted jobs require resubmission. GRU epoch and search best checkpoints are snapshots, not automatic resume. A cancelled or failed upload can leave local files. Remove retired job directories offline only after checking dependencies.

For 16 GB RAM start with AVX_WORKERS=1, 2 threads, 6 GiB, GPU 0. At most two worker processes. The per-worker RSS watchdog is sampled, not a hard OS quota. CPU limits are thread hints. GPU percent controls the GRU CUDA allocator only. DuckDB filters by dates before loading selected candles. The selected matrix and joined data must fit memory. Large tick context should be aggregated externally first.

schema.json v1 describes ordered float32 features and output. strategy.json v1 binds rules to the model ID. Preserve config.json for cost assumptions. prediction.py defines batch input version, modelId, features and rows and returns version, modelId, unit and predictions. Export attempts ONNX for Ridge and both tree estimators. Only artifacts passing parity on up to 512 rows are written (rtol 1e-4, atol 1e-5). Inspect onnxUnavailable if conversion fails. GRU uses TorchScript and separate scaler, PySR a formula. The future consumer must reproduce feature and calendar semantics. No Rust or order entry code is included.
