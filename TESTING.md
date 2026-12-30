## Release checks

The existing Python research regression run passed 59 tests with one optional Torch case skipped. The new stream suite passed 10 tests, including locally generated binary WebSocket frames for CE and PE, delayed labeling, closed-session processing, archive validation, restricted instruments and frozen candidate fitting. Rust release tests passed eight checks across the replay library, executable and stream. The React TypeScript check and production build passed.

Additional local checks included FastAPI request guards and job cancellation, a DOM smoke test of all five tabs through a test adapter supplying the browser Origin header, a temporary PostgreSQL 17 event table and Redis expiry. No actual browser rendering was verified. The test harness used Linux and Python 3.12. The suites were run separately during development. No live Kite account, production database, Windows machine, real option fills, forward profitability, trade frequency or latency target was verified.

## Before enabling simulated entries

1. Start a new recording with paper entries disabled. Check that feed age updates and that completed candles progress after the open. Compare instrument name, strike, expiry, bid, ask, depth and lot size against your own broker display.
2. Stop the feed and confirm no positions were opened. Test the stop and exit controls in an isolated paper session. Check that quantity is a whole lot and that premium times quantity and fees fit the selected budget.
3. Verify that stale or missing data suppress new entries. An outage may prevent an exit. Preserve any unresolved ledger and the corresponding wire file for reconciliation.
4. Keep the application running after the close and check Daily learning and the session directory. Verify sampled labels against the received packet sequence. Preserve new out-of-sample sessions. Repeated selection on the same period can inflate observed results.
5. Treat paper P&L, index hits and the number of candidate opportunities as separate measurements. Never assume all three improve together.
