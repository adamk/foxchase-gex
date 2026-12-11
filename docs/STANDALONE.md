# Standalone free-edition installation and operation

This candidate calculates SPX/NDX basic GEX locally. No Foxchase calculation API, owner credentials, production service or commercial account is required. Market-data access remains subject to your own provider authorization and terms. Actual provider behavior is not newly qualified by offline tests.

## Install

Use Python 3.9 or newer and a private user-owned directory. The isolated qualification uses Python 3.12 on macOS and an existing Linux qualification guest where available. Do not install over a running production collector.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

The existing setup wizard remains the supported manual route for your own Schwab Client ID, Client Secret and OAuth authorization. Tokens stay in your local configuration directory. Do not commit `.env`, tokens or archive files. On POSIX, restrict credential files to mode 0600 and their parent directory to 0700; on Windows, use a private user ACL. No live authorization is performed by the release qualification.

## Credential-free preview

```sh
.venv/bin/python -m gex_client.synthetic_demo --port 8765
```

Open http://127.0.0.1:8765. Synthetic inputs and labels require no credentials. Stop with Ctrl-C. This development preview is not a public web deployment.

## User-authorized dashboard

```sh
.venv/bin/python run.py
```

Open http://127.0.0.1:8765 and complete the existing local setup process. Do not bind this single-owner setup publicly. The dashboard's local cache and collector operate independently; running both can duplicate market-data fetches. For minimal request volume, prefer collector-backed history/replay and avoid unnecessary live dashboard refreshes.

## User-authorized headless capture

Configure the same private credential/token paths used by your local setup. Choose a separate user-owned archive directory:

```sh
export FOXCHASE_GEX_DATA_DIR="$PWD/local-archive"
export FOXCHASE_GEX_FORWARD_AUDIT=0
.venv/bin/python -m gex_client.collector --once
# For the existing weekday collection loop:
.venv/bin/python -m gex_client.collector --interval 60
```

The collector no longer requires the dashboard server or any calculation URL. `--base-url`, `FOXCHASE_GEX_LOCAL_URL`, and the three-argument Python `collect_once(base_url, symbol, session_id)` signature are retained for compatibility; the base URL and session identity are not used for local calculation. `FOXCHASE_GEX_API_URL` is no longer read by this collector.

Each symbol uses the original `fetch_sanitized_snapshot` workflow, normally one CALL and one PUT chain request. Existing provider size-fallback and OAuth-recovery behavior remains unchanged. Local calculation adds zero provider requests and eliminates the former compute POST. `--once` intentionally retains its original behavior outside the weekday loop; do not schedule it unintentionally.

The existing 09:30–16:00 Eastern weekday collection window and minimum 30-second interval are unchanged. This is not a new exchange-holiday scheduler. OAuth probes, alerts and optional forward audit retain their prior behavior. Notification URLs are optional user configuration, not Foxchase dependencies. Forward audit is previously public shadow functionality, not part of the new classifier; disabling it in the example avoids extra local sidecar state.

Schema-v2 archive fields, causal input, request/response timing, source hashes, method identifiers and frame integrity hashes remain available. “Response timestamp” now marks completion of local computation, not a remote HTTP response. Archive readers and replay remain read-only. Do not rewrite older captures to adopt the new basic labels or method identifiers. Configure `FOXCHASE_GEX_REQUIRED_MOUNT` when writing to a removable volume so the existing mount safeguard fails closed.

The optional systemd example in `deploy/standalone` is a template only. Substitute your own user and paths, inspect permissions and schedule it independently. No service is installed or activated by this candidate.

## Release boundary

The MIT notice is unchanged. Public badge names are descriptive geometry, not proprietary commercial interpretation. Advanced cross-index intelligence, named profile recognition, structural templates and analytical state are absent. Neither synthetic tests nor basic arithmetic establish live-provider semantics, trading effectiveness or data-redistribution rights.

### Net GEX alignment timeline

The single row shows SPX and NDX alignment at each observed capture time in Eastern Time. Green means both positive, red both negative, and amber divergent. A hollow gray dot marks zero and solid gray marks unavailable. Hover or tap a dot for the recorded values, capture ages and cross-index time difference.

For local history, select the same session on both charts. Moving either slider selects the timeline marker and evaluates the most recent capture from each index at or before that time. Each capture must be within 90 seconds and use compatible calculation metadata. Historical captures can be asynchronous. Live and replay retain the additional 60-second pairing limit. Availability depends on the local archive.
