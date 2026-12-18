"""Docker wizard remains opt-in, loopback-hosted, and session-locked."""
import importlib
import secrets
import time

import pytest


def test_docker_wizard_requires_one_time_unlock(monkeypatch, tmp_path):
    appmod = importlib.import_module("gex_client.app")
    monkeypatch.setenv("GEX_DOCKER_SETUP_WIZARD", "1")
    monkeypatch.setenv("GEX_DOCKER_SETUP_ACCESS_KEY", "T" * 64)
    monkeypatch.setenv("GEX_DOCKER_SETUP_STARTED_AT", str(time.time()))
    monkeypatch.setenv("FOXCHASE_GEX_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(appmod, "_render_setup", lambda *args, **kwargs: ("wizard available", 200))

    app = appmod.app
    config = {key: app.config.get(key) for key in
              ("SECRET_KEY", "LOCAL_SETUP_ENABLED", "SESSION_COOKIE_SECURE", "TESTING")}
    app.config.update(SECRET_KEY="test-" + secrets.token_urlsafe(40),
                      LOCAL_SETUP_ENABLED=True, SESSION_COOKIE_SECURE=False, TESTING=True)
    try:
        client = app.test_client()
        base = "http://127.0.0.1:8766"
        assert client.get("/setup", base_url=base).status_code == 404
        assert client.get("/operator/reauthorize-schwab", base_url=base).status_code == 404
        assert client.get("/docker-setup/unlock?key=wrong", base_url=base).status_code == 404
        assert client.get("/docker-setup/unlock?key=" + "T" * 64,
                          base_url="http://evil.example:8766").status_code in {400, 404}
        response = client.get("/docker-setup/unlock?key=" + "T" * 64, base_url=base)
        assert response.status_code == 303
        assert response.headers["Location"] == "/setup"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert client.get("/setup", base_url=base).status_code == 200
        assert client.get("/docker-setup/unlock?key=" + "T" * 64, base_url=base).status_code == 404
        assert client.get("/setup", base_url="http://evil.example:8766").status_code in {400, 404}
        with client.session_transaction(base_url=base) as sess:
            sess["docker_setup_until"] = time.time() - 1
        assert client.get("/setup", base_url=base).status_code == 404
    finally:
        app.config.update(config)


def test_wizard_unlock_disabled_in_normal_docker(monkeypatch):
    appmod = importlib.import_module("gex_client.app")
    monkeypatch.delenv("GEX_DOCKER_SETUP_WIZARD", raising=False)
    client = appmod.app.test_client()
    assert client.get("/docker-setup/unlock?key=x",
                      base_url="http://127.0.0.1:8766").status_code == 404


def test_docker_compose_setup_is_opt_in_and_bound_to_loopback():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    compose = (root / "compose.yaml").read_text()
    assert "profiles: [setup]" in compose
    assert '"127.0.0.1:8766:8765"' in compose
    assert 'command: ["wizard"]' in compose
    assert "down -v" not in (root / "docker/start.py").read_text()
