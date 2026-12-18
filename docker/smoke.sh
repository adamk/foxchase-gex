#!/usr/bin/env bash
# Use a fresh project and no Schwab credentials.
set -euo pipefail
: "${COMPOSE_PROJECT_NAME:?Use a disposable Compose project}"
[[ "$COMPOSE_PROJECT_NAME" == gexsmoke* ]] || exit 2
docker compose --profile history config -q
docker compose up -d --build --wait --wait-timeout 90 dashboard
test "$(docker compose port dashboard 8765)" = "127.0.0.1:8765"
docker compose exec -T dashboard python - <<'PY'
import os
from pathlib import Path
assert os.getuid() == 10001
assert not Path('/srv/.env').exists()
assert not Path('/srv/gex_client/static/templates').exists()
assert not Path('/state/config/schwab_credentials.json').exists()
for directory in ('config', 'archive'):
    root = Path('/state') / directory
    assert root.stat().st_mode & 0o777 == 0o700
    (root / 'smoke-marker').write_text('persistent')
PY
docker compose up -d --force-recreate --wait --wait-timeout 90 dashboard
docker compose exec -T dashboard python - <<'PY'
from pathlib import Path
for directory in ('config', 'archive'):
    path = Path('/state') / directory / 'smoke-marker'
    assert path.read_text() == 'persistent'
    path.unlink()
PY
python3 - <<'PY'
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError
base = 'http://127.0.0.1:8765'
for symbol in ('SPX','NDX'):
    request = Request(base+'/api/gex/'+symbol, headers={'X-GEX-Session':'compose-test'})
    with urlopen(request, timeout=10) as response:
        assert json.load(response)['synthetic'] is True
for path,headers,code in [('/setup',{},404),('/',{'Host':'invalid.example'},400)]:
    try:
        urlopen(Request(base+path, headers=headers), timeout=5)
        raise AssertionError(path)
    except HTTPError as error:
        assert error.code == code, error.code
PY
