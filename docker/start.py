"""Container-only launcher. The browser setup wizard stays loopback-only."""
import os
import secrets
import sys
import tempfile
import warnings
from getpass import getpass, GetPassWarning
from pathlib import Path


def setup():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Run setup in an interactive terminal.")
    warnings.simplefilter("error", GetPassWarning)
    from gex_client import local_setup, schwab

    first = not local_setup.load_credentials()
    if first:
        key = getpass("Schwab app key: ").strip()
        secret = getpass("Schwab secret: ").strip()
        if not key or not secret:
            raise SystemExit("Both fields are required.")
        os.environ.update(SCHWAB_CLIENT_ID=key, SCHWAB_CLIENT_SECRET=secret)

    state = secrets.token_urlsafe(32)
    print("Open this private link in your browser and authorize access:")
    print(schwab.authorization_url(state=state))
    callback = getpass("Paste the full redirected URL (hidden): ")
    schwab.exchange_authorization_response(callback, expected_state=state)
    if first:
        local_setup.save_credentials(key, secret, local_setup.DEFAULT_REDIRECT_URI)
    print("Authorization saved. Start or recreate the dashboard.")


def serve():
    from gex_client.app import app
    from waitress import serve as run

    # Docker forwards the host's loopback port over its private bridge.
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
    run(app, listen="0.0.0.0:8765", threads=4, max_request_body_size=16384)


def main(command):
    os.umask(0o077)
    os.environ.update(GEX_ENV="production", GEX_LOCAL_SETUP_ENABLED="0",
                      PYTHON_DOTENV_DISABLED="1", GEX_DATA_PROVIDER="schwab")
    if command == "setup":
        try:
            setup()
        except Exception:
            raise SystemExit("Setup failed. Check credentials and retry with a new callback.") from None
        return
    if command not in ("dashboard", "collector"):
        raise SystemExit("Use dashboard, setup or collector.")
    config = Path(os.environ["FOXCHASE_GEX_CONFIG_DIR"])
    if not (config / "schwab_credentials.json").exists():
        if command == "collector":
            raise SystemExit("Run setup before enabling history.")
        print("Synthetic demo only. Use docker compose run --rm dashboard setup for Schwab.")
        with tempfile.TemporaryDirectory() as folder:
            os.environ.update(GEX_DATA_PROVIDER="synthetic", FOXCHASE_GEX_CONFIG_DIR=folder,
                              FOXCHASE_GEX_DATA_DIR=folder + "/archive")
            serve()
        return
    if command == "collector":
        from gex_client.collector import main as collect
        sys.argv = [sys.argv[0]]
        collect()
    else:
        serve()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) == 2 else "")
