from __future__ import annotations

import os
import hmac
import ipaddress
import secrets
import threading
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests
from dotenv import load_dotenv
from flask import Flask, abort, jsonify, make_response, redirect, render_template, request, session
from jinja2 import ChoiceLoader, FileSystemLoader, PrefixLoader
from werkzeug.security import check_password_hash

from gex_client import auth_health, auth_lifecycle
from gex_client import local_setup, schwab
from gex_client import basic_compute, synthetic_provider
from gex_client.archive import list_sessions, snapshot, timeline
from gex_client import live_replay
from gex_client.schwab import (
    SchwabError,
    fetch_sanitized_snapshot,
    token_path,
)


if os.getenv("GEX_DATA_PROVIDER") != "synthetic":
    load_dotenv()

app = Flask(__name__, template_folder="templates", static_folder="static")
_PACKAGE_TEMPLATE_LOADER = app.jinja_loader
_HOSTED_TEMPLATE_DIRECTORY = Path(app.static_folder or "static") / "templates"
app.jinja_loader = ChoiceLoader([
    PrefixLoader({"hosted": FileSystemLoader(str(_HOSTED_TEMPLATE_DIRECTORY))}),
    _PACKAGE_TEMPLATE_LOADER,
])
runtime_mode = os.getenv("GEX_ENV", "production").strip().lower()
local_mode = runtime_mode in {"development", "local", "test"}
local_setup_enabled = local_mode and os.getenv("GEX_LOCAL_SETUP_ENABLED", "") == "1"
session_secret = os.getenv("GEX_SESSION_SECRET") or None
if session_secret is None and local_setup_enabled:
    try:
        session_secret = local_setup.get_or_create_session_secret()
    except local_setup.CredentialStoreError:
        session_secret = None
_DOCKER_UNLOCK_LOCK = threading.Lock()
_DOCKER_UNLOCK_USED = False

app.config.update(
    SECRET_KEY=session_secret,
    SESSION_COOKIE_NAME="gex_operator_session",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=not local_mode,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    LOCAL_SETUP_ENABLED=local_setup_enabled,
    FOXCHASE_GEX_PORT=int(os.getenv("FOXCHASE_GEX_PORT", "8765")),
    MAX_CONTENT_LENGTH=16_384,
)

_PRESENCE: dict[str, float] = {}
_RESULT_CACHE: dict[str, dict] = {}
_RESULT_CACHE_SECONDS = 20

_OPERATOR_REAUTH_MESSAGES = {
    "success": "Authorization refreshed. Schwab authentication was validated.",
    "state_mismatch": (
        "This authorization no longer matches the current session. Restart authorization "
        "and use the newest Schwab tab."
    ),
    "code_rejected": (
        "Schwab rejected this authorization code. Restart authorization and use the newest "
        "redirected URL."
    ),
    "invalid_client": "Schwab rejected the configured Client ID or Client Secret.",
    "local_save_error": "Schwab authorization could not be saved locally.",
    "invalid_callback": "Paste the complete redirected https://127.0.0.1 URL and try again.",
    "unknown": "Could not complete Schwab reauthorization. Restart authorization and try again.",
}


def _session_id() -> str:
    value = request.headers.get("X-GEX-Session", "").strip()
    if not value or len(value) > 128:
        raise ValueError("X-GEX-Session is required")
    return value


def _remote_json(method: str, path: str, session_id: str, payload=None):
    # Retain this seam for existing consumers and tests; computation is local only.
    if path == "gex" and method == "POST":
        return 200, basic_compute.calculate(payload)
    if path == "presence":
        now = time.monotonic()
        _PRESENCE[session_id] = now
        for key, stamp in list(_PRESENCE.items()):
            if now - stamp > 90:
                del _PRESENCE[key]
        if len(_PRESENCE) > 1024:
            del _PRESENCE[min(_PRESENCE, key=_PRESENCE.get)]
        return 200, {"online": len(_PRESENCE), "ttl_seconds": 90}
    raise ValueError("unsupported local calculation operation")


@app.before_request
def docker_setup_access_gate():
    """Reject all wizard requests until a local operator unlocks the session."""
    if os.getenv("GEX_DOCKER_SETUP_WIZARD") != "1":
        return None
    if request.host not in {"127.0.0.1:8766", "localhost:8766"}:
        abort(404)
    if request.path == "/docker-setup/unlock":
        return None
    if not (
        session.get("docker_setup_unlocked") is True
        and time.time() < float(session.get("docker_setup_until", 0))
    ):
        abort(404)
    return None


@app.get("/docker-setup/unlock")
def docker_setup_unlock():
    if os.getenv("GEX_DOCKER_SETUP_WIZARD") != "1":
        abort(404)
    if request.host not in {"127.0.0.1:8766", "localhost:8766"}:
        abort(404)
    token = os.getenv("GEX_DOCKER_SETUP_ACCESS_KEY", "")
    provided = request.args.get("key", "")
    issued = float(os.getenv("GEX_DOCKER_SETUP_STARTED_AT", "0"))
    if (
        len(token) < 43 or len(provided) > 256
        or time.time() - issued > 1200 or time.time() < issued
        or not hmac.compare_digest(provided, token)
    ):
        abort(404)
    global _DOCKER_UNLOCK_USED
    with _DOCKER_UNLOCK_LOCK:
        if _DOCKER_UNLOCK_USED:
            abort(404)
        _DOCKER_UNLOCK_USED = True
    session.clear()
    session["docker_setup_unlocked"] = True
    session["docker_setup_until"] = time.time() + 1800
    response = redirect("/setup", code=303)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    return response


@app.before_request
def isolate_synthetic_credentials():
    if os.getenv("GEX_DATA_PROVIDER") == "synthetic" and (
        request.path.startswith(("/setup", "/operator", "/api/operator", "/api/setup"))
    ):
        return jsonify({"error": "brokerage authorization disabled in synthetic mode"}), 404


@app.after_request
def no_store_api(response):
    authenticated_dashboard = (
        request.path == "/" and session.get("operator_authenticated") is True
    )
    if (
        request.path.startswith("/api/")
        or request.path.startswith("/operator/")
        or request.path.startswith("/setup")
        or authenticated_dashboard
    ):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _operator_auth_ready() -> bool:
    username = os.getenv("GEX_OPERATOR_USERNAME", "").strip()
    password_hash = os.getenv("GEX_OPERATOR_PASSWORD_HASH", "").strip()
    secret = app.config.get("SECRET_KEY")
    return bool(
        username
        and password_hash
        and isinstance(secret, str)
        and len(secret.encode("utf-8")) >= 32
    )


def _operator_gate():
    if _local_setup_request():
        return None
    if not _operator_auth_ready():
        return jsonify({"error": "operator authentication is not configured"}), 503
    if session.get("operator_authenticated") is not True:
        return jsonify({"error": "operator login required"}), 401
    return None


def _csrf_token() -> str:
    token = session.get("operator_csrf_token")
    if not isinstance(token, str) or len(token) < 32:
        token = secrets.token_urlsafe(32)
        session["operator_csrf_token"] = token
    return token


def _operator_reauthorization_pending() -> bool:
    state = session.get("operator_schwab_oauth_state")
    return isinstance(state, str) and 32 <= len(state) <= 1024


def _dashboard_template_name(local_operator_access: bool) -> str:
    if not local_mode and not local_operator_access and (
        _HOSTED_TEMPLATE_DIRECTORY / "index.html"
    ).is_file():
        return "hosted/index.html"
    return "index.html"


def _valid_csrf() -> bool:
    expected = session.get("operator_csrf_token", "")
    supplied = request.form.get("csrf_token", "")
    if not isinstance(expected, str) or not isinstance(supplied, str) or not expected:
        return False
    try:
        return hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8"))
    except UnicodeError:
        return False


def _local_setup_request() -> bool:
    if not app.config.get("LOCAL_SETUP_ENABLED"):
        return False
    if os.getenv("GEX_DOCKER_SETUP_WIZARD") == "1":
        # Host-port forwarding makes the client address a Docker gateway, not
        # loopback. The separate wizard requires a short-lived bearer unlock
        # before enabling any existing setup or operator authorization route.
        return (
            request.host in {"127.0.0.1:8766", "localhost:8766"}
            and session.get("docker_setup_unlocked") is True
            and time.time() < float(session.get("docker_setup_until", 0))
        )
    try:
        remote_is_loopback = ipaddress.ip_address(request.remote_addr or "").is_loopback
        host = urlsplit(f"//{request.host}").hostname or ""
        host_is_loopback = host.lower() == "localhost" or ipaddress.ip_address(host).is_loopback
        return remote_is_loopback and host_is_loopback
    except ValueError:
        return False


def _setup_status_payload() -> dict:
    configured = local_setup.credential_status()
    client_id = bool(configured["client_id_configured"])
    client_secret = bool(configured["client_secret_configured"])
    token = token_path().is_file()
    oauth_state = session.get("local_schwab_oauth_state")
    return {
        "ready": client_id and client_secret and token,
        "client_id_configured": client_id,
        "client_secret_configured": client_secret,
        "token_configured": token,
        "authorization_pending": isinstance(oauth_state, str) and len(oauth_state) >= 32,
    }


def _reauthorization_mode(configured: dict, setup_status: dict) -> bool:
    credentials_configured = (
        configured["client_id_configured"] and configured["client_secret_configured"]
    )
    if not credentials_configured:
        return False
    if setup_status["token_configured"]:
        return True
    if auth_lifecycle.load_lifecycle(migrate_legacy=False) is not None:
        return True
    health = auth_health.load_status()
    return bool(
        health.get("health") == "reauthorization_required"
        or health.get("interactive_authorized_at")
        or health.get("pending_interactive_authorized_at")
    )


_LOCAL_OAUTH_FAILURE_MESSAGES = {
    "state_mismatch": (
        "This authorization no longer matches the current setup session. "
        "Click Restart Schwab Authorization and use the newest Schwab tab."
    ),
    "code_rejected": (
        "Schwab rejected this authorization code. Start a new authorization "
        "and paste the newest redirected URL."
    ),
    "invalid_client": (
        "Schwab rejected the Client ID or Client Secret. Verify them in the "
        "Schwab Developer Portal."
    ),
    "local_save_error": (
        "Schwab authorization succeeded, but Foxchase GEX could not save the "
        "local authorization state."
    ),
}


def _render_setup(error_message: str | None = None, status_code: int = 200):
    if not isinstance(app.config.get("SECRET_KEY"), str) or len(app.config["SECRET_KEY"]) < 32:
        return "Local setup session key is unavailable; no credentials were saved.", 503
    configured = local_setup.credential_status()
    setup_status = _setup_status_payload()
    response = make_response(
        render_template(
            "setup.html",
            csrf_token=_csrf_token(),
            credential_source=configured["source"],
            authorization_pending=setup_status["authorization_pending"],
            credentials_configured=(
                configured["client_id_configured"]
                and configured["client_secret_configured"]
            ),
            reauthorization_mode=_reauthorization_mode(configured, setup_status),
            error_message=error_message,
        ),
        status_code,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _authorization_redirect(code: int = 302):
    if _local_setup_request():
        state = secrets.token_urlsafe(32)
        session["local_schwab_oauth_state"] = state
        try:
            return redirect(schwab.authorization_url(state=state), code=code)
        except Exception:
            session.pop("local_schwab_oauth_state", None)
            raise
    state = secrets.token_urlsafe(32)
    session["operator_schwab_oauth_state"] = state
    try:
        return redirect(schwab.authorization_url(state=state), code=code)
    except Exception:
        session.pop("operator_schwab_oauth_state", None)
        raise


def _hosted_authorization_response_error(value: str) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 8192:
        return "invalid_callback"
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or parsed.hostname != "127.0.0.1"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or parsed.path not in ("", "/")
            or parsed.fragment
        ):
            return "invalid_callback"
        query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=16)
    except (ValueError, UnicodeError):
        return "invalid_callback"
    codes = query.get("code", [])
    states = query.get("state", [])
    if len(codes) != 1 or not codes[0] or len(codes[0]) > 4096:
        return "invalid_callback"
    if len(states) != 1 or not 32 <= len(states[0]) <= 1024:
        return "state_mismatch"
    return None


@app.get("/")
def dashboard():
    if _local_setup_request() and os.getenv("GEX_DATA_PROVIDER", "schwab") != "synthetic" and not _setup_status_payload()["ready"]:
        return redirect("/setup", code=303)
    local_operator_access = _local_setup_request()
    operator_authenticated = (
        not local_operator_access and session.get("operator_authenticated") is True
    )
    operator_reauthorization_pending = (
        operator_authenticated and _operator_reauthorization_pending()
    )
    connected_notice = False
    if isinstance(app.config.get("SECRET_KEY"), str) and len(app.config["SECRET_KEY"]) >= 32:
        connected_notice = bool(session.pop("schwab_connected_notice", False))
    reauthorization_notice = None
    operator_csrf_token = None
    if operator_authenticated:
        notice_key = session.pop("operator_reauthorization_notice", None)
        if isinstance(notice_key, str) and notice_key in _OPERATOR_REAUTH_MESSAGES:
            reauthorization_notice = {
                "kind": "success" if notice_key == "success" else "error",
                "message": _OPERATOR_REAUTH_MESSAGES[notice_key],
            }
        operator_csrf_token = _csrf_token()
    return render_template(
        _dashboard_template_name(local_operator_access),
        local_operator_access=local_operator_access,
        operator_authenticated=operator_authenticated,
        operator_reauthorization_pending=operator_reauthorization_pending,
        operator_csrf_token=operator_csrf_token,
        synthetic_data=os.getenv("GEX_DATA_PROVIDER", "schwab") == "synthetic",
        operator_reauthorization_notice=reauthorization_notice,
        schwab_connected=connected_notice,
    )


@app.get("/setup")
def local_setup_page():
    if not _local_setup_request():
        abort(404)
    # Saved credentials remain available for proactive weekly reauthorization.
    return _render_setup()


@app.post("/setup/credentials")
def save_local_schwab_credentials():
    if not _local_setup_request():
        abort(404)
    if not isinstance(app.config.get("SECRET_KEY"), str) or len(app.config["SECRET_KEY"]) < 32:
        return "Local setup session key is unavailable; no credentials were saved.", 503
    if not _valid_csrf():
        return "Invalid form session. Reload the setup page and try again.", 400

    configured = local_setup.credential_status()
    if configured["source"] == "environment":
        return _render_setup("Schwab credentials are already configured in the environment.", 409)
    if configured["source"] == "incomplete_environment":
        return _render_setup(
            "The environment contains an incomplete Schwab credential pair. Configure both values or remove the partial override.",
            409,
        )
    if configured["source"] == "local_file":
        return _render_setup("Local credentials are already saved. Continue to Schwab below.", 409)

    client_id = request.form.get("client_id", "")
    client_secret = request.form.get("client_secret", "")
    redirect_uri = request.form.get("redirect_uri", local_setup.DEFAULT_REDIRECT_URI)
    try:
        local_setup.save_credentials(client_id, client_secret, redirect_uri)
    except local_setup.CredentialStoreError:
        return _render_setup(
            "Credentials could not be saved securely. Check the values and local file permissions, then try again.",
            400,
        )
    return redirect("/setup", code=303)


@app.post("/setup/complete")
def complete_local_schwab_setup():
    if not _local_setup_request():
        abort(404)
    if not isinstance(app.config.get("SECRET_KEY"), str) or len(app.config["SECRET_KEY"]) < 32:
        return "Local setup session key is unavailable; no authorization response was processed.", 503
    if not _valid_csrf():
        return "Invalid form session. Reload the setup page and try again.", 400
    configured = local_setup.credential_status()
    if not (configured["client_id_configured"] and configured["client_secret_configured"]):
        return _render_setup(
            "Save a valid Schwab Client ID and Client Secret before completing authorization.",
            409,
        )
    expected_state = session.get("local_schwab_oauth_state")
    if not isinstance(expected_state, str) or len(expected_state) < 32:
        return _render_setup("Start a new Schwab authorization before pasting its redirect URL.", 409)

    authorization_response = request.form.get("authorization_response", "")
    if not authorization_response or len(authorization_response) > 8192:
        return _render_setup("Paste the complete Schwab redirect URL and try again.", 400)
    try:
        schwab.exchange_authorization_response(
            authorization_response, expected_state=expected_state
        )
    except Exception as exc:
        # Never log provider text or the submitted callback, which contains the code.
        failure_class = getattr(exc, "failure_class", None)
        safe_failure_class = (
            failure_class
            if isinstance(failure_class, str) and failure_class in _LOCAL_OAUTH_FAILURE_MESSAGES
            else "unknown"
        )
        app.logger.warning("Local Schwab authorization exchange failed: %s", safe_failure_class)
        return _render_setup(
            _LOCAL_OAUTH_FAILURE_MESSAGES.get(
                safe_failure_class,
                "Could not complete Schwab authorization. Start a new authorization and paste the newest redirected URL.",
            ),
            400,
        )
    session.pop("local_schwab_oauth_state", None)
    session["schwab_connected_notice"] = True
    return redirect("/", code=303)


@app.route("/operator/login", methods=["GET", "POST"])
def operator_login():
    if not _operator_auth_ready():
        return "Operator authentication is not configured.", 503
    if request.method == "GET":
        response = make_response(
            render_template("operator_login.html", csrf_token=_csrf_token(), error=False)
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    if not _valid_csrf():
        return "Invalid form session. Reload the login page and try again.", 400

    expected_username = os.getenv("GEX_OPERATOR_USERNAME", "").strip()
    password_hash = os.getenv("GEX_OPERATOR_PASSWORD_HASH", "").strip()
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    valid = False
    if len(username) <= 256 and len(password) <= 256 and len(password_hash) <= 2000:
        try:
            password_ok = check_password_hash(password_hash, password)
        except (ValueError, TypeError):
            password_ok = False
        try:
            username_ok = hmac.compare_digest(
                username.encode("utf-8"), expected_username.encode("utf-8")
            )
        except UnicodeError:
            username_ok = False
        valid = password_ok and username_ok
    if not valid:
        response = make_response(
            render_template("operator_login.html", csrf_token=_csrf_token(), error=True), 401
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    # Flask's signed-cookie session has no server-side identifier. Clearing it
    # and issuing a newly signed authenticated session prevents fixation.
    session.clear()
    session.permanent = True
    session["operator_authenticated"] = True
    session["operator_csrf_token"] = secrets.token_urlsafe(32)
    return redirect("/", code=303)


@app.route("/operator/logout", methods=["GET", "POST"])
def operator_logout():
    denied = _operator_gate()
    if denied:
        return denied
    if request.method == "GET":
        response = make_response(
            render_template("operator_logout.html", csrf_token=_csrf_token())
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    if not _valid_csrf():
        return "Invalid form session. Reload and try again.", 400
    session.clear()
    return redirect("/operator/login", code=303)


@app.get("/api/operator/auth-status")
def operator_auth_status():
    denied = _operator_gate()
    if denied:
        return denied
    status = auth_lifecycle.operator_status()
    status["reauthorization_pending"] = _operator_reauthorization_pending()
    return jsonify(status)


@app.get("/operator/reauthorize-schwab")
def operator_reauthorize_schwab():
    denied = _operator_gate()
    if denied:
        return denied
    try:
        return _authorization_redirect()
    except SchwabError:
        return "Schwab reauthorization is not configured.", 503


@app.post("/operator/complete-schwab-reauthorization")
def operator_complete_schwab_reauthorization():
    # The hosted callback form is deliberately separate from the loopback-only
    # self-hosted setup wizard and its /setup/complete exchange path.
    if _local_setup_request():
        abort(404)
    denied = _operator_gate()
    if denied:
        return denied
    if not _valid_csrf():
        return "Invalid form session. Reload the dashboard and try again.", 400

    expected_state = session.get("operator_schwab_oauth_state")
    if not isinstance(expected_state, str) or len(expected_state) < 32:
        session["operator_reauthorization_notice"] = "state_mismatch"
        return redirect("/", code=303)

    authorization_response = request.form.get("authorization_response", "")
    callback_error = _hosted_authorization_response_error(authorization_response)
    if callback_error:
        session["operator_reauthorization_notice"] = callback_error
        return redirect("/", code=303)

    try:
        schwab.exchange_authorization_response(
            authorization_response, expected_state=expected_state
        )
    except Exception as exc:
        # The submitted callback contains an authorization code. Log only the
        # allowlisted failure class, never exception text or request data.
        failure_class = getattr(exc, "failure_class", None)
        safe_failure_class = (
            failure_class
            if isinstance(failure_class, str)
            and failure_class in _OPERATOR_REAUTH_MESSAGES
            and failure_class != "success"
            else "unknown"
        )
        app.logger.warning(
            "Hosted Schwab reauthorization failed: %s", safe_failure_class
        )
        session["operator_reauthorization_notice"] = safe_failure_class
        return redirect("/", code=303)

    session.pop("operator_schwab_oauth_state", None)
    session["operator_reauthorization_notice"] = "success"
    return redirect("/", code=303)


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "service": "foxchase-gex-local-client"})


@app.get("/api/setup-status")
def setup_status():
    """Report only whether local OAuth inputs exist; never return their values."""
    if not _local_setup_request():
        abort(404)
    return jsonify(_setup_status_payload())


@app.get("/api/gex/<symbol>")
def gex(symbol: str):
    try:
        session_id = _session_id()
        display_symbol = symbol.upper().strip()
        if display_symbol not in {"SPX", "NDX"}:
            return jsonify({"error": "supported symbols are SPX and NDX"}), 400

        now = time.time()
        cache_key = (os.getenv("GEX_DATA_PROVIDER", "schwab"), display_symbol)
        cached = _RESULT_CACHE.get(cache_key)
        if cached and now - cached["timestamp"] < _RESULT_CACHE_SECONDS:
            result = dict(cached["result"])
            result["client_cached"] = True
            result["client_cache_age_seconds"] = round(now - cached["timestamp"], 1)
            return jsonify(result)

        provider = os.getenv("GEX_DATA_PROVIDER", "schwab")
        if provider == "synthetic":
            snapshot = synthetic_provider.snapshot(display_symbol)
        elif provider == "schwab":
            snapshot = fetch_sanitized_snapshot(display_symbol)
        else:
            raise ValueError("unsupported data provider")
        status, result = _remote_json("POST", "gex", session_id, snapshot)
        if status >= 400:
            return jsonify(result), status
        if provider == "synthetic":
            result["source"] = "synthetic"
            result["synthetic"] = True
        result["client_cached"] = False
        result["client_cache_age_seconds"] = 0
        _RESULT_CACHE[cache_key] = {"timestamp": now, "result": dict(result)}
        return jsonify(result)
    except (SchwabError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 502


# This is the only hosted endpoint used by the optional community counter.
_COMMUNITY_PRESENCE = "https://compute.foxchasetrading.com/api/community/presence"
_presence_secret = secrets.token_bytes(32)


@app.post("/api/presence/community")
def community_heartbeat():
    # Never forward request bodies, cookies, browser headers or local identifiers.
    if os.getenv("GEX_DATA_PROVIDER") == "synthetic":
        abort(404)
    if (request.headers.get("X-GEX-Community") != "opt-in"
            or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or request.content_length or request.args):
        abort(400)
    try:
        local_id = _session_id()
    except ValueError:
        abort(400)
    opaque_id = hmac.digest(_presence_secret, local_id.encode(), "sha256").hex()
    try:
        with requests.Session() as client:
            client.trust_env = False  # no .netrc, proxy or environmental credentials
            response = client.post(
                _COMMUNITY_PRESENCE, headers={"X-GEX-Session": opaque_id},
                timeout=(2, 3), allow_redirects=False,
            )
            if response.status_code == 200:
                payload = response.json()
                if isinstance(payload, dict):
                    count = payload.get("online")
                    if (payload.get("metric") == "browser_heartbeats"
                            and payload.get("scope") == "shared_service"
                            and type(count) is int and count >= 0):
                        return jsonify(online=count)
    except (requests.RequestException, ValueError):
        pass
    return jsonify(error="Community count unavailable"), 503


@app.route("/api/presence", methods=["GET", "POST"])
def presence():
    try:
        session_id = _session_id()
        status, result = _remote_json(request.method, "presence", session_id)
        return jsonify(result), status
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 502


@app.get("/api/history/<symbol>/sessions")
def history_sessions(symbol: str):
    try:
        return jsonify({"symbol": symbol.upper(), "sessions": list_sessions(symbol)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/history/<symbol>/<day>/timeline")
def history_timeline(symbol: str, day: str):
    try:
        points = timeline(symbol, day)
        if not points:
            return jsonify({"error": "historical session not found"}), 404
        return jsonify({"symbol": symbol.upper(), "date": day, "timeline": points})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/history/<symbol>/<day>/snapshot")
def history_snapshot(symbol: str, day: str):
    try:
        index = int(request.args.get("index", "-1"))
        result = snapshot(symbol, day, index)
        if result is None:
            return jsonify({"error": "historical snapshot not found"}), 404
        return jsonify(result)
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/live-replay/<symbol>/timeline")
def live_replay_timeline(symbol: str):
    gate = _operator_gate()
    if gate is not None:
        return gate
    if set(request.args) - {"after"}:
        return jsonify({"error": "invalid replay cursor"}), 400
    try:
        return jsonify(live_replay.timeline(symbol, request.args.get("after")))
    except live_replay.ReplayUnavailable:
        return jsonify({"error": "replay archive unavailable"}), 503
    except ValueError:
        return jsonify({"error": "invalid replay request"}), 400


@app.get("/api/live-replay/<symbol>/snapshot")
def live_replay_snapshot(symbol: str):
    gate = _operator_gate()
    if gate is not None:
        return gate
    if set(request.args) != {"captured_at"}:
        return jsonify({"error": "invalid replay timestamp"}), 400
    try:
        return jsonify(live_replay.snapshot(symbol, request.args["captured_at"]))
    except live_replay.ReplayUnavailable:
        return jsonify({"error": "replay archive unavailable"}), 503
    except LookupError:
        return jsonify({"error": "replay snapshot unavailable"}), 404
    except ValueError:
        return jsonify({"error": "invalid replay request"}), 400
