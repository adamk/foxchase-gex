"""Start a loopback-only synthetic demonstration in an empty temporary namespace."""
import os
import tempfile
from pathlib import Path


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    # Do not inherit brokerage credentials, notification destinations or private paths.
    allowed = {key: value for key, value in os.environ.items()
               if key in {'PATH', 'LANG', 'LC_ALL', 'SYSTEMROOT', 'TEMP', 'TMP'}}
    os.environ.clear()
    os.environ.update(allowed)
    with tempfile.TemporaryDirectory(prefix='foxchase-free-synthetic-') as directory:
        os.chmod(directory, 0o700)
        for name in ('FOXCHASE_GEX_CONFIG_DIR', 'FOXCHASE_GEX_DATA_DIR'):
            os.environ[name] = str(Path(directory) / name.lower())
        os.environ.update(GEX_DATA_PROVIDER='synthetic', GEX_ENV='test',
                          GEX_LOCAL_SETUP_ENABLED='0', PYTHON_DOTENV_DISABLED='1')
        from gex_client.app import app
        app.run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)


if __name__ == '__main__':
    main()
