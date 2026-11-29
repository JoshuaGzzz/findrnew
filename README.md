# FINDr — Campus Lost & Found (Pure Python)

Campus lost-and-found system for **CpE 411 — Data Structures and Algorithms**.
Every Data Structure, Algorithm, authentication check, and local JSON persistence layer runs **100% in Python** using the standard library only (Python 3.9+, zero `pip` or `npm` installs required). The browser holds only thin static HTML, CSS, and interactive UI JavaScript (`static/`) that calls the Python `/api/*` server.

## Quick Start

```bash
python3 app.py
```

Then open **http://127.0.0.1:3000** in your browser.

Optional flags:
```bash
python3 app.py --host 127.0.0.1 --port 3000
```

## Demo Accounts & Editing Logins

All accounts live in **`backend/accounts.json`**:

| Username | Password | Role | Name |
|---|---|---|---|
| `staff` | `2026` | `staff` | Front Desk Staff |
| `guard2` | `2026` | `staff` | Guard Reyes |
| `jamie` | `1234` | `student` | Jamie Cruz |
| `ana` | `1234` | `student` | Ana Reyes |
| `marco` | `1234` | `student` | Marco Tan |
| `rafael` | `1234` | `student` | Rafael Gomez |
| `trisha` | `1234` | `student` | Trisha Mendoza |

You can edit who can log in **three ways**:
1. **Edit `backend/accounts.json`** directly in any text editor — Python detects file changes automatically and reloads accounts without restarting the server.
2. **Sign in as Staff (`staff` / `2026`) → Accounts tab** to add, edit, or delete student and staff accounts in the UI.
3. **Click Sign in → Create account** to register a new student account.

## Data Structures & Algorithms (100% Python in `backend/findr_dsa/`)

| Where in FINDr | Data Structure / Algorithm | Python Module | Complexity |
|---|---|---|---|
| Find item by ID & filter date windows | Binary Search vs. Linear Search vs. Jump Search | `searching.py` | `O(log n)` vs `O(n)` vs `O(√n)` |
| Keep `by_id` / `by_time` sorted & order search results | Merge Sort (stable) | `sorting.py` | `O(n log n)` |
| O(1) item store, drop-off codes, sessions, accounts, lookalikes | Chained Hash Table (djb2 + auto-resize) | `structures.py` | `O(1)` avg |
| Keyword & prefix search + live autocomplete | Prefix Trie | `structures.py` | `O(L + matches)` |
| Front desk drop-off & claim verification queues | FIFO Queue (linked-list backed) | `structures.py` | `O(1)` enqueue/dequeue |
| Retention cleanup (oldest unclaimed item first) | Binary Min-Heap (Priority Queue) | `structures.py` | `O(log n)` push/pop |
| Staff one-click Undo & per-item transition history | Bounded LIFO Stack | `structures.py` | `O(1)` push/pop |
| Append-only chain-of-custody Audit Log & Pulse stream | Singly Linked List | `structures.py` | `O(1)` append |
| "Did you mean" typo correction & claim ownership check | Levenshtein Edit Distance (DP) + synonym canonicalization | `text.py` | `O(a × b)` |

Open the **System Pulse** tab (`#pulse`) to watch live Python operations across every tab, trace Linear vs. Jump vs. Binary search over the real 60-item campus inventory, run multi-size benchmarks, inspect the live Trie / Hash Table / Queues / Min-Heap / Undo Stack, and review algorithm trade-offs.

Run the CLI benchmark directly:
```bash
PYTHONPATH=backend python3 -m findr_dsa.benchmark --sizes 1000 10000 100000
```

## Project Layout

```text
app.py                      # One-command local server launcher (python3 app.py)
vercel.json                 # Static frontend + Python serverless API config
api/index.py                # Vercel Python API handler
static/
  index.html                # Thin HTML shell
  style.css                 # Styling & dark mode
  app.js                    # UI-only fetch client (zero DSA/backend logic)
backend/
  accounts.json             # Editable user accounts (hot-reloaded)
  data.json                 # Auto-created local inventory persistence (gitignored)
  seed_data.py              # 60 campus items + 18 missing reports seed
  findr_store.py            # Pure-Python domain engine & persistence
  findr_api.py              # Pure-Python REST API + static file server
  server.py                 # Secondary server entrypoint
  findr_dsa/                # All DSA implementations in Python
  tests/                    # Python unit, store, and HTTP API tests
```

## Running Tests

If `pytest` is installed:
```bash
PYTHONPATH=backend pytest backend/tests
```

## Deploy on Vercel

`vercel.json` serves `static/` as the frontend and routes `/api/*` to `api/index.py` (bundling `backend/**`). Because serverless filesystems are read-only, `backend/findr_api.py` automatically falls back to ephemeral `/tmp/findr_*.json` storage on Vercel while keeping full local persistence when run via `python3 app.py`.

For multi-instance Vercel deployments, set a `FINDR_SECRET` environment variable (any random 32+ character string) in your Vercel project settings so signed session tokens stay valid across cold starts. Locally, FINDr automatically generates a per-machine random secret in `backend/.findr_secret` (gitignored).
