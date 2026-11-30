"""Public net GEX consumes only stored calculated display fields."""
import importlib
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from gex_client import live_replay
from gex_client.archive import archive_snapshot, net_gex_fields

app_module = importlib.import_module("gex_client.app")


@pytest.mark.parametrize("symbol", ["SPX", "NDX"])
def test_net_gex_projection_and_authenticated_replay(monkeypatch, tmp_path, symbol):
    monkeypatch.setenv("FOXCHASE_GEX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GEX_OPERATOR_USERNAME", "local-test")
    monkeypatch.setenv("GEX_OPERATOR_PASSWORD_HASH", generate_password_hash("test-only"))
    monkeypatch.setitem(app_module.app.config, "SECRET_KEY", "synthetic-session-key-for-test-only")
    monkeypatch.setitem(app_module.app.config, "SESSION_COOKIE_SECURE", False)
    monkeypatch.setitem(app_module.app.config, "LOCAL_SETUP_ENABLED", False)
    current = datetime(2025, 6, 2, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(live_replay, "_now", lambda: current)
    for index, value in enumerate((-2, 0)):
        archive_snapshot(
            symbol, {"display_symbol": symbol, "strikes": [{"strike": 100, "gex": 999}],
                     "structure": {"net_gex": value, "method_version": "synthetic-v1"},
                     "unit": "shares per $ move", "expiration_date": "2025-06-02"},
            current - timedelta(minutes=1 - index),
            causal_input={"fixture_only": "excluded-from-timeline"},
        )
    archive_bytes = {path: path.read_bytes() for path in tmp_path.rglob("*.jsonl")}
    assert archive_bytes
    client = app_module.app.test_client()
    replay = f"/api/live-replay/{symbol}/timeline"
    assert client.get(replay).status_code == 401
    assert client.get("/operator/login").status_code == 200
    with client.session_transaction() as session:
        csrf = session["operator_csrf_token"]
    assert client.post("/operator/login", data={"username": "local-test",
                       "password": "test-only", "csrf_token": csrf}).status_code == 303
    historical = client.get(f"/api/history/{symbol}/2025-06-02/timeline").json["timeline"]
    response = client.get(replay)
    assert response.status_code == 200
    assert "excluded-from-timeline" not in response.get_data(as_text=True)
    recorded = response.json["points"]
    assert [point["index"] for point in historical] == [0, 1]
    assert [point["cursor"] for point in recorded] == [1, 2]
    assert [point["captured_at"] for point in historical] == [
        point["captured_at"] for point in recorded
    ]
    for points in (historical, recorded):
        assert [point["net_gex"] for point in points] == [-2, 0]
        for point in points:
            assert point["unit"] == "shares per $ move"
            assert point["method_version"] == "synthetic-v1"
            assert point["expiration_date"] == "2025-06-02"
            assert "strikes" not in point
    assert "frame_content_hash" in recorded[0]
    assert client.get(f"{replay}?after=1").json["points"] == recorded[1:]
    assert client.get(f"{replay}?after=2").json["points"] == []
    assert {path: path.read_bytes() for path in tmp_path.rglob("*.jsonl")} == archive_bytes
    malformed = net_gex_fields({"net_gex": True, "unit": {"canary": 1},
                                "method_version": [], "expiration_date": 20250602})
    assert all(value is None for value in malformed.values())
    assert net_gex_fields({"net_gex": None, "structure": {"net_gex": 2}})["net_gex"] is None


def test_net_gex_display_model():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for display model regression tests")
    subprocess.run([node, str(Path(__file__).with_name("test_net_gex_ui.js"))], check=True)
