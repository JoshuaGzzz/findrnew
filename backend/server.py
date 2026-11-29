"""FINDr Python server entrypoint (delegates to backend/findr_api.py).

    python3 backend/server.py
    python3 backend/server.py --port 3000
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from findr_api import ApiHandler, create_default_store, make_handler, run_server  # noqa: E402,F401


def main() -> None:
    ap = argparse.ArgumentParser(description="FINDr Pure-Python server")
    ap.add_argument("--demo", action="store_true", help="optional compatibility flag (local Python storage is always active)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 3000)))
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--data", default=None, help="path to data.json")
    ap.add_argument("--accounts", default=None, help="path to accounts.json")
    args = ap.parse_args()
    run_server(host=args.host, port=args.port, data_path=args.data, accounts_path=args.accounts)


if __name__ == "__main__":
    main()
