#!/usr/bin/env python3
"""FINDr — Campus Lost & Found (Pure Python, standard library only).

Run with:
    python3 app.py
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from findr_api import run_server  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="FINDr Pure-Python Lost & Found Server")
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="bind address (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 3000)), help="port (default: 3000)")
    ap.add_argument("--data", default=None, help="path to data.json (default: backend/data.json)")
    ap.add_argument("--accounts", default=None, help="path to accounts.json (default: backend/accounts.json)")
    args = ap.parse_args()
    run_server(host=args.host, port=args.port, data_path=args.data, accounts_path=args.accounts)


if __name__ == "__main__":
    main()
