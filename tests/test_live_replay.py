import importlib
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from gex_client.archive import archive_snapshot
from gex_client import live_replay


ET = ZoneInfo("America/New_York")
app_module = importlib.import_module("gex_client.app")
DAY = datetime(2026, 10, 2, 10, 0, tzinfo=ET)


def capture(tmp_path, symbol, minute, spot, *, causal_input=None):
    archive_snapshot(
        symbol,
        {"display_symbol": symbol, "spot": spot,
         "strikes": [{"strike": spot, "gex": spot / 10}]},
        datetime(2026, 10, 2, 9, minute, tzinfo=ET),
        causal_input=causal_input,
    )


def test_current_session_timeline_and_timestamped_snapshot(monkeypatch, tmp_path):
    monkeypatch.setenv("FOXCHASE_GEX_DATA_DIR", str(tmp_path))
    capture(tmp_path, "SPX", 30, 6800, causal_input={"private_probe": "never-export"})
    capture(tmp_path, "SPX", 31, 6810)
    capture(tmp_path, "NDX", 30, 25000)
    monkeypatch.setattr(live_replay, "_now", lambda: DAY)
    monkeypatch.setitem(app_module.app.config, "LOCAL_SETUP_ENABLED", True)
    client = app_module.app.test_client()

    for symbol, expected in (("SPX", 2), ("NDX", 1)):
        response = client.get(f"/api/live-replay/{symbol}/timeline",
                              base_url="http://127.0.0.1:8765")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        points = response.json["points"]
        assert len(points) == expected
        assert points == sorted(points, key=lambda p: p["cursor"])
        latest = points[-1]["captured_at"]
        selected = client.get(f"/api/live-replay/{symbol}/snapshot",
                              query_string={"captured_at": latest},
                              base_url="http://127.0.0.1:8765")
        assert selected.status_code == 200
        assert selected.json["display_symbol"] == symbol
        assert selected.json["captured_at"] == latest
        assert selected.json["replay"] is True
        assert "causal_input" not in selected.json
        assert "never-export" not in selected.get_data(as_text=True)

    after = client.get("/api/live-replay/SPX/timeline?after=1",
                       base_url="http://127.0.0.1:8765")
    assert len(after.json["points"]) == 1


def test_duplicate_handling_and_conflict(monkeypatch, tmp_path):
    monkeypatch.setenv("FOXCHASE_GEX_DATA_DIR", str(tmp_path))
    path = archive_snapshot("SPX", {"display_symbol": "SPX", "spot": 6800,
                                    "strikes": [{"strike": 6800, "gex": 1}]},
                            datetime(2026, 10, 2, 9, 30, tzinfo=ET))
    first = path.read_bytes()
    with path.open("ab") as stream:
        stream.write(first)
    assert len(live_replay.timeline("SPX", now=DAY)["points"]) == 1
    capture(tmp_path, "SPX", 30, 6810)
    with pytest.raises(live_replay.ReplayUnavailable, match="conflicting"):
        live_replay.timeline("SPX", now=DAY)


def test_bad_hash_future_capture_and_incomplete_line(monkeypatch, tmp_path):
    monkeypatch.setenv("FOXCHASE_GEX_DATA_DIR", str(tmp_path))
    path = archive_snapshot("SPX", {"display_symbol": "SPX", "spot": 6800,
                                    "strikes": [{"strike": 6800, "gex": 1}]},
                            datetime(2026, 10, 2, 9, 30, tzinfo=ET))
    with path.open("ab") as stream:
        stream.write(b'{"partial":')
    assert len(live_replay.timeline("SPX", now=DAY)["points"]) == 1
    path.write_bytes(path.read_bytes().replace(b'"spot":6800', b'"spot":6801'))
    with pytest.raises(live_replay.ReplayUnavailable):
        live_replay.timeline("SPX", now=DAY)

    path.unlink()
    capture(tmp_path, "SPX", 31, 6810)
    with pytest.raises(live_replay.ReplayUnavailable):
        live_replay.timeline("SPX", now=datetime(2026, 10, 2, 9, 30, tzinfo=ET))


def test_hosted_gate_and_invalid_requests(monkeypatch, tmp_path):
    monkeypatch.setenv("FOXCHASE_GEX_DATA_DIR", str(tmp_path))
    capture(tmp_path, "SPX", 30, 6800)
    monkeypatch.setattr(live_replay, "_now", lambda: DAY)
    monkeypatch.setitem(app_module.app.config, "LOCAL_SETUP_ENABLED", False)
    monkeypatch.setitem(app_module.app.config, "SECRET_KEY", "test-only-session-secret-32-bytes-long")
    monkeypatch.setattr(app_module, "_operator_auth_ready", lambda: True)
    client = app_module.app.test_client()
    assert client.get("/api/live-replay/SPX/timeline").status_code == 401
    with client.session_transaction() as session:
        session["operator_authenticated"] = True
    assert client.get("/api/live-replay/SPX/timeline").status_code == 200
    assert client.get("/api/live-replay/SPX/timeline?after=bad").status_code == 400
    assert client.get("/api/live-replay/SPX/snapshot?captured_at=wrong").status_code == 404
    assert client.get("/api/live-replay/OTHER/timeline").status_code == 400


def test_live_replay_slider_dom():
    script = Path(__file__).with_name("test_live_replay_ui.js")
    result = subprocess.run(["node", str(script)], capture_output=True, text=True,
                            timeout=10, check=False)
    assert result.returncode == 0, result.stderr
    assert "LIVE_REPLAY_UI_PASS" in result.stdout


@pytest.fixture
def collector_client(monkeypatch, tmp_path):
    monkeypatch.setenv("FOXCHASE_GEX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FOXCHASE_GEX_DASHBOARD_SOURCE", "collector")
    monkeypatch.setenv("GEX_DATA_PROVIDER", "schwab")
    monkeypatch.setattr(live_replay, "_now", lambda: DAY)
    monkeypatch.setattr(app_module, "fetch_sanitized_snapshot",
                        lambda *_: pytest.fail("unexpected upstream request"))
    monkeypatch.setattr(app_module, "_RESULT_CACHE", {})
    monkeypatch.setitem(app_module.app.config, "LOCAL_SETUP_ENABLED", True)
    client = app_module.app.test_client()
    client.environ_base["HTTP_X_GEX_SESSION"] = "dashboard"
    return client


def dashboard_frame(symbol, minute=59, provider="Schwab", **changes):
    from gex_client.basic_compute import calculate
    stamp = DAY.replace(hour=9, minute=minute)
    causal = {"symbol": symbol, "spot": 6800, "expiration_date": "2026-10-02",
              "contracts": [{"option_type": "CALL", "strike": 6800, "gamma": 0.002,
                             "open_interest": 120, "multiplier": 100}]}
    result = calculate(causal, now=stamp)
    result.update(changes)
    return archive_snapshot(symbol, result, stamp, causal_input=causal,
                            provenance={"provider": provider})


@pytest.mark.parametrize("symbol", ["SPX", "NDX"])
def test_collector_dashboard_reuses_latest_without_repricing(collector_client, symbol, monkeypatch):
    client = collector_client
    monkeypatch.setattr(app_module, "_setup_status_payload", lambda: pytest.fail("credential lookup"))
    assert b'data-collector-only="true"' in client.get("/", base_url="http://127.0.0.1:8765").data
    assert client.get("/api/setup-status", base_url="http://127.0.0.1:8765").json["ready"]
    path = dashboard_frame(symbol)
    dashboard_frame(symbol, 57, spot=6700)  # Older backfill appended last.
    with path.open("ab") as stream:
        stream.write(b'{"partial":')
    url = "/api/gex/" + symbol
    for _ in range(3):
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        result = response.json
        assert result["spot"] == 6800 and result["display_symbol"] == symbol
        assert result["collector_snapshot"] and result["client_cache_age_seconds"] == 60
        assert result["captured_at"] == result["updated_at"]
        assert "causal_input" not in result and "contracts" not in result
    monkeypatch.setattr(live_replay, "_now", lambda: DAY.replace(minute=1))
    assert client.get(url).status_code == 503  # No rolling extension on refresh.


@pytest.mark.parametrize("changes", [{"provider": "demo"}, {"synthetic": True}, {"spot": 0},
                                     {"expiration_date": "2026-10-01"}, {"strikes": []},
                                     {"minute": 58}, {"source": "synthetic"}])
def test_collector_dashboard_fails_closed(collector_client, changes):
    dashboard_frame("SPX", **changes)
    response = collector_client.get("/api/gex/SPX")
    assert response.status_code == 503
    assert response.json == {"error": "Fresh collector data unavailable."}


def test_collector_dashboard_no_direct_cache_or_fallback(collector_client, monkeypatch):
    import time
    app_module._RESULT_CACHE[("schwab", "SPX")] = {"timestamp": time.time(), "result": {}}
    url = "/api/gex/SPX"
    assert collector_client.get(url).status_code == 503
    path = dashboard_frame("SPX")
    path.write_bytes(path.read_bytes().replace(b"6800", b"6801"))
    assert collector_client.get(url).status_code == 503
    monkeypatch.setenv("FOXCHASE_GEX_DASHBOARD_SOURCE", "collector-typo")
    assert collector_client.get(url).status_code == 503
