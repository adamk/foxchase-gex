"""Exercise Docker's hidden-input setup without contacting Schwab."""
import os
from pathlib import Path
import runpy
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_docker_build_context_matches_public_runtime():
    allowed = (ROOT / "PUBLIC_RUNTIME_FILES.txt").read_text().splitlines()
    extra = ["PUBLIC_RUNTIME_FILES.txt", "tools/build_public_runtime.py",
             "tools/check_public_release.py", "docker/start.py"]
    assert (ROOT / ".dockerignore").read_text().splitlines() == [
        "**", *["!" + name for name in allowed + extra]
    ]


def test_terminal_setup_and_renewal(tmp_path, monkeypatch, capsys):
    from gex_client import local_setup, schwab

    monkeypatch.setattr(os, "environ", os.environ.copy())
    for key in list(os.environ):
        if key.startswith(("SCHWAB_", "FOXCHASE_", "GEX_")):
            monkeypatch.delenv(key)
    tmp_path.chmod(0o700)
    monkeypatch.setenv("FOXCHASE_GEX_CONFIG_DIR", str(tmp_path))
    setup = runpy.run_path(str(ROOT / "docker/start.py"))["setup"]
    monkeypatch.setitem(setup.__globals__, "sys", Mock())
    monkeypatch.setattr("secrets.token_urlsafe", lambda size: "Z" * 43)
    callback = "https://127.0.0.1/?code=mock&state=" + "Z" * 43
    reply = Mock(ok=True)
    reply.json.return_value = dict(access_token="fixture-only", expires_in=1800)
    post = Mock(return_value=reply)
    monkeypatch.setattr(schwab.requests, "post", post)
    monkeypatch.setattr(schwab, "validate_authenticated_connection", Mock())
    monkeypatch.setattr(schwab, "record_pending_interactive_authorization", Mock())
    hidden = Mock(side_effect=["sample", "dummy-password", callback, callback])
    monkeypatch.setitem(setup.__globals__, "getpass", hidden)
    setup()
    assert local_setup.load_credentials()["client_id"] == "sample"
    assert schwab.load_tokens()["access_token"] == "fixture-only"
    for key in ("SCHWAB_CLIENT_ID", "SCHWAB_CLIENT_SECRET"):
        monkeypatch.delenv(key)
    setup()
    assert post.call_count == 2
    assert hidden.call_count == 4
    output = capsys.readouterr().out
    assert "dummy-password" not in output and callback not in output
    monkeypatch.setitem(setup.__globals__, "getpass", Mock(return_value=callback + "bad"))
    with pytest.raises(schwab.SchwabError):
        setup()
    assert post.call_count == 2
