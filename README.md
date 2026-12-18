# Foxchase GEX: free self-hosted edition

Foxchase GEX is an MIT-licensed dashboard and recorder for SPX and NDX 0DTE gamma exposure. Both Docker and native Python installations calculate GEX on your own machine. The [calculation code](gex_client/basic_compute.py) and [terrain rules](gex_client/basic_terrain.py) are public. No Foxchase server or subscription is required.

For live data, your installation connects directly to Schwab using your own credentials. The browser loads Plotly from its public CDN. Use only market data you are authorized to access. The software license does not grant market data redistribution rights.

## Platform screenshots

The screenshots below show the **hosted Foxchase GEX platform** on December 18, 2026, using recorded production market data. They are provided as a visual reference; the free self-hosted edition uses local basic GEX calculation and terrain rules and **does not include every proprietary hosted feature** shown here. See [Basic terrain rules](docs/BASIC_TERRAIN.md) for the free edition's exact capabilities.

### Net GEX dashboard

![Foxchase GEX live Net GEX view with NDX and SPX charts and gamma structure legend](docs/images/gex-net-gex-dashboard.webp)

### SPX and NDX strike profiles

![Foxchase GEX NDX and SPX gamma exposure by strike with spot markers and session replay sliders](docs/images/gex-strike-profiles.webp)

## Upgrading from hosted calculations

If an older installation reports HTTP 410 or a retired calculation service, update to the current self-hosted version. For Docker, follow the update command below and keep the existing state volume. For native installs, update the source and dependencies in your existing environment and restart the dashboard and any active collector. Current installations calculate locally even when community reporting is off. Historical sessions keep their recorded labels.

## Docker Compose quick start

Use Docker with Linux containers and the Compose plugin on x86-64 or ARM64 (including a Raspberry Pi with a 64-bit OS). No host Python installation is needed. Stop any other dashboard using port 8765 first.

```sh
git clone https://github.com/adamk/foxchase-gex.git
cd foxchase-gex
docker compose up -d --build dashboard
```

Open [the dashboard](http://127.0.0.1:8765). On a fresh installation it starts in **synthetic demo mode** with temporary data. No Schwab login is needed for the demo. This builds locally and does not publish a Docker image.

### Connect your own Schwab Market Data app

Use the developer setup below with the exact callback `https://127.0.0.1`. The browser setup wizard stays disabled in Docker. Run these commands from a private interactive terminal in the repository.

```sh
docker compose --profile history down
docker compose run --rm dashboard setup
docker compose up -d dashboard
```

Enter the key and secret at the hidden prompts. Open the printed private link in your browser, sign in and paste the entire redirected URL into the hidden prompt even if the page fails to load. Clear the clipboard afterward. Keep the link and callback private. Repeat these commands for reauthorization. Saved credentials are reused. Do not run another collector or desktop login against the same token files.

### Optional Docker browser reauthorization (local host only)

The terminal-based `setup` above remains the default and works without a browser wizard. If you prefer a browser interface, start the **opt-in, temporary** setup service from the Docker host:

```sh
docker compose --profile setup up --build setup-web
```

The service prints a **private one-time local URL** in Terminal. Open it on the same computer at `127.0.0.1:8766`, then follow the setup wizard. Existing app credentials are reused; the redirect from Schwab to `https://127.0.0.1` may show a connection error, which is expected. Paste its complete URL into the wizard. The unlock link is valid for 20 minutes and the unlocked browser session for 30 minutes; restart the setup service if either expires. **Stop the setup service with Ctrl-C when finished.** If this is the first authorization and your dashboard was running in synthetic demo mode, restart the dashboard with `docker compose up -d dashboard` to load the new saved credentials.

The wizard is disabled on ordinary Docker dashboard and collector instances. Docker Compose binds its temporary port to the **host's IPv4 loopback only**, and the wizard requires the private, randomly generated unlock URL. It does not authenticate remote viewers or make it safe to publish Docker port 8766 to a network. Do not expose the service through a reverse proxy, share the link, paste OAuth callbacks into logs, or run the wizard on an untrusted host. Someone with Docker or host-admin access can already read the persisted state volume. The printed link can appear in Docker logs, so treat those logs as private and stop the service when done.

This option uses the existing shared `state` volume, including the current credentials and token store. Keep `down -v` **off** all setup commands. Automatic access-token refresh continues as before. If other applications share the same Schwab app/token files, coordinate their authorization first. The terminal workflow remains the fallback.

### Optional recording and maintenance

- Enable the market-hours collector after authorization with `docker compose --profile history up -d --build`. Keep using that profile for updates if recording is enabled.
- Check status with `docker compose --profile history ps`. The dashboard health check verifies HTTP availability only. Check the data label and capture time separately.
- Update with `git pull --ff-only` followed by `docker compose up -d --build`. Services restart automatically unless stopped.
- Stop both services with `docker compose --profile history down`. Retain the named `state` volume. Removing it (including with `down -v`) deletes credentials, tokens and recorded history. Files have restricted permissions but are not encrypted by this app. Protect Docker access, the host disk and backups.
- The host port is bound to IPv4 loopback. On a remote Docker host, use a private SSH tunnel such as `ssh -N -L 8765:127.0.0.1:8765 user@your-server`, then open the same local address. Keep the port off public networks. The dashboard has no viewer login. Other local users and containers on its Compose network may access the data.

The native Python setup below remains available.


## Active sessions and optional community reporting

**Local** counts active browser-session IDs, not unique people. The dashboard keeps up to 1,024 IDs in process memory. Restarting resets the count and each worker has its own view. No account, IP address or browser fingerprint is used to calculate this number. The browser stores a random ID in sessionStorage. New tabs and incognito contexts can create separate IDs.

**Community is off by default.** On a live dashboard, open **Community → Include this browser** to see the shared Foxchase count and contribute your active sessions. The choice is saved in localStorage for this dashboard address and browser profile. Uncheck it to stop future reports across tabs. A request already in progress may finish. The synthetic demo and headless collector never report community presence.

While enabled, the dashboard server sends an empty HTTPS POST to the Foxchase community presence endpoint every 30 seconds with an opaque session code derived using a random server-process key. Foxchase receives the server’s network address and normal HTTP metadata, which may appear in access logs. The report excludes browser cookies, account information, credentials, trades and market data. The shared service counts hashed codes. Older clients can also contribute to the count. Local and shared totals overlap.

A session stops counting after 90 seconds by default and a later API request cleans it up. This timeout applies to the count, not to access log retention. Multiple workers or restarts may temporarily overcount sessions. If the service is unreachable, the community count shows **Unavailable** and local calculations continue.

## Standalone basic calculation and classification

The interactive dashboard and headless collector calculate basic GEX locally. Charts, NET GEX, signed changes, basic sign alignment, terrain badges, local history and replay remain available without a Foxchase calculation service. Old archives retain their original labels.

New captures use the [documented terrain rules](docs/BASIC_TERRAIN.md). Older recordings may show different labels because replay preserves the original classification.

For each strike, the calculator multiplies each contract’s supplied gamma by open interest and the contract multiplier, then subtracts put exposure from call exposure. The chart scales SPX by 0.0065 and NDX by 2.5. These values are not directly comparable across indices and do not establish dealer positioning. The calculator rejects missing gamma and skips contracts with zero gamma or zero open interest.

See [standalone operation](docs/STANDALONE.md) for installation, credential boundaries, headless capture and archive compatibility.

## Credential-free synthetic preview

Install dependencies as described below, then run:

```sh
python -m gex_client.synthetic_demo --port 8765
```

Open http://127.0.0.1:8765. The preview uses an empty temporary configuration/archive namespace, disables dotenv loading and brokerage authorization endpoints, and never calls the provider adapter. Inputs are deterministic for a selected symbol and current Eastern date. The browser loads the existing Plotly library from its public CDN; it does not contact a market-data provider. Synthetic data is prominently labeled. Stop with Ctrl-C; temporary state is deleted. Do not expose this development server publicly.

## 1. Create a Schwab developer app

You need a regular Schwab brokerage account and a separate account on the [Schwab Developer Portal](https://developer.schwab.com/).

1. Register or sign in at the Schwab Developer Portal.
2. In your developer profile, request the **Individual Developer** role if you do not already have it.
3. Request access to **Trader API - Individual** and wait for approval.
4. Open the developer dashboard and create an app.
5. Select **Market Data Production**. This dashboard reads option-chain market data and does not place orders, so Accounts and Trading access is not required.
6. Use an app name such as `Foxchase Trading GEX Local`.
7. Set the callback URL to exactly `https://127.0.0.1` with no trailing slash.
8. Submit the app and wait until its status is **Ready for use**. A pending or provisionally approved app will not authenticate.
9. Open the approved app's details and copy its **Client ID** and **Client Secret**. Never post either value or commit them to Git.

The callback URL in the portal and `.env` must match exactly, including capitalization, protocol, port, path, and trailing slash.

## 2. Install Foxchase Trading GEX

Python 3.9 or newer is required.

```bash
git clone https://github.com/adamk/foxchase-gex.git
cd foxchase-gex
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Windows setup

Install Python 3.9 or newer, then use PowerShell from the repository folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python run.py
```

In Command Prompt, activate with `.venv\Scripts\activate.bat`. Open
[http://127.0.0.1:8765](http://127.0.0.1:8765) after the local server starts.
The package installs the cross-process token lock and Windows timezone data
automatically; no manual locking setup is needed.

## 3. Connect Schwab in the local dashboard

Start Foxchase GEX:

```bash
python run.py
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). On first run, the local
dashboard opens the Schwab setup wizard. Copy the **Client ID** and **Client
Secret** from your Schwab Developer Portal app details. The redirect URI
defaults to `https://127.0.0.1` and must exactly match the callback registered
with Schwab.

Choose **Save Schwab credentials**. Foxchase GEX saves these credentials on your
computer in `~/.foxchase-gex/schwab_credentials.json`, then returns to the setup
page without navigating away. On Linux and macOS, the file and directory use
`0600` and `0700` permissions. On Windows, the files inherit the ACL of the
user-profile configuration directory because Windows does not expose equivalent
POSIX mode bits; keep any custom configuration directory under a private user
profile path.
The secret is submitted only to this local app and to Schwab's token endpoint;
it is not returned to the browser after saving and is not sent to Foxchase
Trading. Foxchase GEX also creates a local session-signing secret in the same
private directory when needed.

The setup page displays the remaining steps before you leave it:

1. Click **Open Schwab Authorization**. Schwab opens in a new browser tab, and
   the Foxchase GEX setup page stays open in the original tab.
2. Sign in to Schwab and approve the developer app.
3. Schwab redirects to `https://127.0.0.1`. The page may fail to load; this is
   normal for this local callback flow.
4. Keep the browser open and copy the complete URL from the address bar.
5. Return to the still-open Foxchase GEX setup tab and paste the URL into Step 3.
6. Click **Complete Schwab Connection**. The code is exchanged locally through
   the existing OAuth implementation and is neither displayed again nor
   logged. After a successful exchange, the dashboard shows **Schwab Connected
   ✓** and the local Schwab authorization status.

By default, `python run.py` binds to loopback only. Keep it on `127.0.0.1` or
`localhost` while using the setup wizard; the wizard is disabled for
non-loopback hosts. Credentials and OAuth tokens stay on your computer.

## 4. Advanced environment and CLI setup

Manual `.env` setup remains supported for advanced users. Copy the example and
set the values for your own Schwab developer app:

```bash
cp .env.example .env
```

```dotenv
SCHWAB_CLIENT_ID=your_client_id
SCHWAB_CLIENT_SECRET=your_client_secret
SCHWAB_REDIRECT_URI=https://127.0.0.1
```

Environment credentials take precedence over the GUI credential file. To use
the existing terminal flow instead, run `python -m gex_client.login`, open the
printed authorization URL, and paste the full Schwab redirect URL at the hidden
terminal prompt. The token is stored with user-only permissions in
`~/.foxchase-gex/schwab_tokens.json` by default.


## Production UI source and deployment

The production-compatible three-file UI source and guarded deployment mapping
are documented in [`deploy/PRODUCTION_UI.md`](deploy/PRODUCTION_UI.md). The
deployment script requires an exact production UI baseline, creates a
timestamped rollback backup, and never writes root-level `/SHA256SUMS`.

## Local historical archive

Set `FOXCHASE_GEX_DATA_DIR` to the directory where historical snapshots should
be stored. The dashboard automatically shows the historical-session controls once
that directory contains archived sessions. `FOXCHASE_GEX_REQUIRED_MOUNT` can be
set to a mounted drive root; the collector then refuses to write when that drive
is unavailable, preventing data from falling back to the system disk.

The collector calculates locally and does not require a running dashboard server:

```bash
export FOXCHASE_GEX_DATA_DIR=/mnt/t7/foxchase-gex/archive
export FOXCHASE_GEX_REQUIRED_MOUNT=/mnt/t7
python -m gex_client.collector
```

The default interval is 60 seconds for SPX and NDX from 09:30 through 16:00 ET
on weekdays. Set `FOXCHASE_GEX_CAPTURE_SECONDS` to a value of 30 or greater to
change it. Each schema-v2 JSONL archive record contains the computed GEX result
and the sanitized causal option-chain input snapshot, along with request/response timestamps, provenance, and content
hashes. The causal input is minimized; it is still market-data-derived and may
remain subject to Schwab and exchange data terms. The archive does not contain
OAuth tokens, client secrets, account numbers, orders, or positions.

The existing local Historical Session dropdown reads these JSONL sessions
directly. Read about the archive contract, read-only verification, local
publishing, and recovery in:

- [`docs/HISTORY_ARCHITECTURE.md`](docs/HISTORY_ARCHITECTURE.md)
- [`docs/ARCHIVE_SCHEMA.md`](docs/ARCHIVE_SCHEMA.md)
- [`docs/HISTORICAL_PUBLISHING.md`](docs/HISTORICAL_PUBLISHING.md)
- [`docs/ARCHIVE_RECOVERY.md`](docs/ARCHIVE_RECOVERY.md)

### 0DTE Net GEX

The SPX and NDX cards show the signed result in shares per $ move, its polarity,
an intraday chart with a zero line, and signed 5-, 15-, and 30-minute changes.
Hover or tap a point to see its Eastern capture time and signed value. Read the
unit and, where available, the archive source below or beside the chart.

The cards follow each index's existing live, historical session, and replay
controls. Charts use available observations through the selected capture.
Changes use the latest compatible observation at or before the lookback,
within two minutes of that time. The client leaves gaps as gaps. Older
archives without a stored net GEX or supported unit show **Unavailable** for
net GEX while the existing strike-level view remains available. Method versions
are opaque compatibility labels. Changes and alignment require matching
versions. Alignment compares signs only when both captures are from the same
Eastern session and view mode and are within one minute of each other.
Neither polarity nor alignment is a trading signal.

The dashboard calculates basic GEX locally. Local archive
views use already stored results and do not send archives elsewhere.
Recorded replay distinguishes hash-verified archive records from ordinary
local history reads. Live values older than 90 seconds are labeled stale and
excluded from changes and alignment.

### Live Replay

The SPX and NDX charts also offer a Live Replay slider for the **current Eastern
session**. The headless collector above is the ingestion source: each completed
schema-v2 archive record becomes one selectable timestamp. Choose an earlier
point to see that recorded GEX result; choose **Live** to return to the newest
recorded capture. Gaps are not filled, and a delayed newest capture is marked
stale. The separate Historical Session dropdown remains available for older
days.

Live Replay uses the same `FOXCHASE_GEX_DATA_DIR` archive and the existing local
dashboard access controls. Its read-only timeline and snapshot endpoints are
`/api/live-replay/SPX/{timeline,snapshot}` and the equivalent NDX paths. The
snapshot response contains computed GEX output and capture provenance, not the
archived causal option-chain input. No market-data files are distributed with
this repository. Keep your archive and OAuth state outside Git; review the
applicable market-data terms before sharing recorded snapshots.

### Shadow strategy audit

Each successful collector snapshot also appends a shadow-only structural audit
under `FOXCHASE_GEX_DATA_DIR/audit/SPX/YYYY-MM-DD.jsonl`. The record preserves
net gamma, the modeled zero-gamma flip, call/put walls and strength, imbalance,
wall migration, and provisional bull-put, call-credit, and iron-condor
allow/block labels. These labels are research observations only: they never
connect to a broker and cannot place, resize, or close a trade. Raw features are
kept alongside every label so thresholds can be re-scored later without
recollecting the market data.

Set `FOXCHASE_GEX_FORWARD_AUDIT=0` to disable the derived audit while retaining
the ordinary GEX snapshot archive.

The collector includes the production-compatible `foxchase_shadow_gex_v2`
audit module. An optional `FOXCHASE_ALGO_STATE_PATH` supplies same-day research
context; without it, context-dependent observations remain `WATCH`. Optional
dashboard telemetry requires an explicitly configured URL and token. Keep those
values and all state files outside Git. Telemetry is best-effort and is not a
broker/order interface.

The units in `deploy/` are reference examples for a Pi with an external archive
mount. Review the user, paths, mount dependency and bind address before installing;
the dashboard example binds to `0.0.0.0`, unlike the loopback default. They do not
contain the private production identity overrides, credentials or trading units.

## Test

```bash
pip install pytest
pytest
```

## Important

This project is research software, not investment advice. It does not place trades. You are responsible for complying with the terms and market-data rights attached to your brokerage/developer account. Do not commit `.env` or token files; both are ignored by Git.


### Weekly Schwab reauthorization (Windows, macOS and Linux)

Schwab interactive authorization lasts seven days. Automatic access-token refreshes
never extend that deadline. The local dashboard shows the exact UTC deadline and
a live countdown, with warnings starting at 72 hours, increasing at 24 hours and
requiring reauthorization at expiration. You may reauthorize earlier.

Select **Reauthorize Schwab** to open the existing local `/setup` page. Saved
Client ID and Client Secret stay private on your computer and are reused; do not
enter them again unless missing or rejected by Schwab. Open Schwab in the new tab,
approve access, then copy the complete redirected URL into the setup completion
form. A connection error at the callback address is expected. Keep that URL private.
Success requires both token exchange and an authenticated Schwab request. If the
exchange result is ambiguous, do not resubmit it automatically. These instructions
apply only to this local installation, not another machine's collector.
