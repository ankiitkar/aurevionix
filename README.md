# Aurevionix | Accounts and broker connections

Local Windows project. One Express process serves the built React interface and API on http://127.0.0.1:8000. Designed for multiple independent logins on this machine. No school records, existing school database, Python, trading engine, orders or market data storage. Use separate browser profiles for simultaneous logins. The development setup is loopback-only. Do not expose it through a tunnel or public IP.

## Updating an existing installation

Extract into a separate folder and copy your private backend/.env to the new backend folder. Keep the original vault key to decrypt existing broker records. For development set WEB_ORIGIN=http://127.0.0.1:5173. Start PostgreSQL and Redis and stop the previous app before running these from the new project root.

    pnpm i --frozen-lockfile
    pnpm run p:gen
    pnpm run p:status

If the initial migration is pending run pnpm run p:deploy. For an empty database set the local Super Admin credentials in backend/src/seeder/index.ts and run pnpm run p:seed. Clear the password afterward. Existing accounts keep their passwords and can skip seeding.

    pnpm run build
    pnpm run dev

Open http://127.0.0.1:5173. The API listens on 127.0.0.1:8000.

## Request flow

- backend/src/routes/index.ts registers feature routers, the callback, API fallback and frontend hosting.
- routes/<feature>/<feature>.route.ts declares each endpoint. Protected routes run verifyToken, applicable role permissions, Joi validation and the controller in order.
- middlewares/auth.middleware.ts shares access, refresh and callback verification. An active admin role grants Super Admin rights. User and role writes retain the admin-only guard. Personal actions rely on the authenticated user and scoped queries.
- utils/permissions.utils.ts resolves AVX feature permissions against existing database codes. No school or branch associations are used.
- controllers/base.ts returns the existing response format and records successful audited operations. The service and repository files handle business rules and persistence.
- utils/passwordHash.utils.ts uses native bcrypt with cost 10. Seed, create, reset and change hash passwords. Login and current-password checks use compare.

## First installation in Windows PowerShell

Extract into a new directory such as C:\ankit\Aurevionix-Core. Keep your prior projects separate. Open PowerShell in the folder containing Setup.ps1. Use Node.js 22, Docker Desktop with your existing PostgreSQL 17 container and a running Redis service. The account that runs migrations must own the database or have permission to create objects.

    node --version
    npm.cmd install -g pnpm@10.33.4
    docker start postgresql
    docker exec postgresql psql -U postgres -d postgres -tAc "SELECT datname FROM pg_database WHERE datname='aurevionix_core'"
    Test-NetConnection 127.0.0.1 -Port 6379

If the database query returns no name, create the new database once.

    docker exec postgresql createdb -U postgres aurevionix_core

If it exists, use it only if empty or already initialized by this build. Back up before migrating an existing installation. No TimescaleDB extension is required for these account tables.

For a new database, first set SUPER_ADMIN.username and SUPER_ADMIN.password in backend/src/seeder/index.ts. Leave the password blank for an existing initialized database.

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Setup.ps1
    .\Start.cmd

Provide the database login (postgres in the user's existing container), database password, host port (usually 5432), then Redis URL (blank uses local port 6379). Use a strong unique Super Admin password of at most 72 UTF-8 bytes. After seeding, clear the password in the source and rebuild to remove it from compiled output. Avoid committing credentials.

The setup installs locked dependencies, creates backend/.env if missing, deploys the migration, builds both applications and seeds the first account. Repeat setup after a source update. Existing .env files are preserved. The seed exits when any user already exists. The Prisma 6 package.json configuration deprecation warning concerns a future major version.

Open http://127.0.0.1:8000 in the browser. Keep the terminal running. On future days start PostgreSQL and Redis, then run Start.cmd. Ctrl+C exits. Do not run the old Python server or a separate callback checker on 8000.

## Data protection

Keep backend/.env out of Git, support tickets and shared drives. Restrict it to your Windows user. Maintain a protected separate backup of VAULT_KEY and your database. A lost encryption key requires re-entering broker credentials. Never use a public Redis server. Use a separate Redis instance or database for this application. Redis stores role grants by version and short-lived login state. PostgreSQL checks active sessions and membership on each protected request. The application can read permissions from PostgreSQL during Redis outages. Starting or finishing Kite login requires Redis.

Sessions last eight hours with 15-minute access cookies and rotating refresh tokens. Both cookies are HTTP-only, SameSite Lax for local HTTP. Session limits apply on the next sign-in and revoke oldest excess sessions. Editing a user revokes that user's sessions. Roles apply to the selected role only. Super Admin user and role management are owner-only. Grant Session Admin carefully because it expands session visibility and, with Sessions Revoke, revocation across users. Only grant Broker Overview to those who may view masked cross-user metadata. Never share database access with ordinary users.

## Connect brokers

Under Brokers select Add broker, save and then Connect. Saving is not a successful check. Last result is the latest recorded probe. Check connection runs another actual HTTP request and records the time and latency. It never places an order. The results do not establish permissions for historical data, live streaming or automated trading.

* Zerodha. Register http://127.0.0.1:8000/api/zerodha/callback exactly. Enter your client ID, API key and API secret. Connect opens Kite in the current browser. Finish the official login in the same browser profile within five minutes. State is single-use and bound to your application session and connection revision. The backend exchanges the request token and matches the account against the ID you entered. A successful profile request verifies identity. Reconnect when the session expires or is revoked. Never share the URL after login.
* Upstox. Supply an Analytics Token. Verification requests one NIFTY 50 quote and discards the price. The check confirms market quote access only. It cannot establish account ownership.
* Dhan. Enter the client ID and an existing Dhan access token. The adapter checks the profile ID.
* Angel One. Supply an existing SmartAPI JWT (without Bearer prefix), API key, client ID and correct device network fields. Profile verification only.
* Kotak Neo. Supply the API access token for scrip master access. The connector is limited to the CIS base URL and the supported file list response shape. No automated MPIN or TOTP login. Other assigned hosts may fail verification.

Only Zerodha implements interactive sign-in. Other adapters use provider-issued credentials and may need adjustment to your account's current API version, host or permissions. No broker was tested with a real customer account. Do not use another person's credentials. Confirm broker authorization and permitted uses before deploying to others.

Disconnect removes the local Kite access token but retains the encrypted application key and secret. For other providers it removes the stored token credentials. Edit to replace credentials. Delete removes the connection and its local history. These actions do not revoke authorization at the broker. Revoke there separately when required.

## Development

The backend uses the school project's separation of routes, service logic, Prisma repositories, request context and Joi helpers. Relevant AV6 validators are included without the school dependencies. The React UI uses Material UI, Axios and TanStack Query. To run both development processes set WEB_ORIGIN=http://127.0.0.1:5173 in backend/.env and run pnpm run dev. Open that address rather than localhost. Keep the callback at 8000. Restore WEB_ORIGIN=http://127.0.0.1:8000 for Start.cmd.

API prefix /api/v1. The browser sends JSON with X-AVX set to 1 and same-origin cookies. Main modules are auth, user, roles, sessions, history, settings and broker. No test scripts are bundled.

Troubleshooting
* Sign-in rejected after changing ports. Use the exact configured origin and restart the backend.
* Database unavailable. Verify docker port postgresql 5432 and backend/.env. URL-encode special characters if editing manually.
* Kite login failed. Check Redis, exact callback, account ID, credentials, access session and clock. Restart Connect instead of refreshing the callback.
* Address already in use. Stop your old localhost application on port 8000 before starting this one.
