"""Vercel Python serverless function for all /api/* routes (see vercel.json)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "backend")
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import findr_api  # noqa: E402

_STORE = findr_api.create_default_store()


class handler(findr_api.ApiHandler):
    store = _STORE
    static_dir = os.path.join(ROOT, "static")
