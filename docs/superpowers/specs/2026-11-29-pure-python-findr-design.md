# Pure-Python FINDr Architecture — Design Spec

**Date:** 2026-11-29  
**Status:** Ready for Approval (builder check completed)

## Intent & Why
Rebuild FINDr so **Python (standard library only)** is indisputably the primary programming language running 100% of the backend, persistence, authentication, business logic, and Data Structures & Algorithms (CpE 411 Requirements III.A.2 & III.A.5). The frontend consists exclusively of static HTML, CSS, and a thin, interactive UI-only JavaScript controller (`static/app.js`) that renders views and sends `fetch("/api/...")` requests—never implementing DSA, storage, or backend logic in JavaScript.

## Goals, Non-Goals & Constraints
- **Goals:**
  1. Remove all JavaScript DSA, JS store, Supabase client, and Node build tooling (`dsa.js`, `store.js`, `supabase.js`, `build.js`, `package.json`, `package-lock.json`, `findr.html`, `artifact.html`, `smoke.js`, `supabase/`).
  2. Implement every data structure and algorithm exclusively in `backend/findr_dsa/`:
     - Data structures: `HashTable` (separate chaining, djb2 hash, auto-resize), `Trie`, `LinkedList`, `Queue` (backed by `LinkedList`), `Stack` (LIFO), `MinHeap` (priority queue).
     - Algorithms: `linear_search`, `binary_search`, `binary_search_recursive`, `jump_search`, `lower_bound`, `upper_bound`, `range_search_binary`, `range_search_linear`, `merge_sort` (divide & conquer), `insertion_sort`, `levenshtein` (dynamic programming) + `claim_match`, Filipino/brand synonym expansion, and multi-size benchmarking.
  3. Build a complete pure-Python application store (`backend/findr_store.py`) where **every** user and staff workflow executes directly on `findr_dsa` structures:
     - Search (Found + public Missing posts) + autocomplete + typo correction (`Trie`, `HashTable`, `range_search_binary`/`linear`, `merge_sort`, `levenshtein`).
     - Self-service intake & staff verification (`HashTable` drop-off codes & strikes, FIFO `Queue`, smart-match alerts via `report_trie`).
     - Secure claim verification & review (`levenshtein` `claim_match`, 3-attempt lockout, FIFO claim `Queue`).
     - Retention cleanup (`MinHeap` oldest-unclaimed priority queue).
     - Rollback & append-only custody log (global Undo `Stack`, per-item custody `Stack`, append-only `LinkedList` audit trail).
     - System Pulse live telemetry stream, real-inventory Linear vs. Jump vs. Binary trace, date-window comparison, multi-size benchmark, live data structure inspector, and an explicit **Trade-offs & Justification** panel comparing Linear, Jump, Binary, Merge Sort, and Hash Table (CpE 411 ILO2/ILO3).
  4. **Local Python Persistence & Editable Accounts:**
     - Store login accounts in a human-editable `backend/accounts.json` file (hot-reloaded whenever the file's mtime changes on disk, and also editable via a Staff **"Accounts"** tab in the UI + Student sign-up form).
     - Persist all app state (items, reports, claims, alerts, audit trail, undo/history stacks, strikes, retention limit) to `backend/data.json` locally (falling back cleanly to `/tmp/findr_*.json` if running on a read-only serverless filesystem like Vercel).
     - Seed 60 rich campus items (50 searchable across all 11 categories & 4 gates, 6 pending drop-offs, 4 archived/donated) and 18 open missing reports with Wikimedia Commons item photos and graceful `.tile` fallback.
  5. **Zero External Dependencies & Clean Launch:**
     - Standard library Python 3.9+ only (`http.server`, `json`, `threading`, `secrets`, `pathlib`, `unittest`).
     - Run locally with a single command: `python3 app.py` (serves `http://127.0.0.1:3000`).
     - Keep `api/index.py` and `vercel.json` working with the same `BaseHTTPRequestHandler` handler and `static/` directory.
- **Non-Goals:**
  - External Python web frameworks (`FastAPI`, `Flask`, `Streamlit`) or third-party database/auth services (`Supabase`).
  - Password hashing that prevents the owner from reading/editing passwords directly inside `backend/accounts.json` (plain editable JSON is explicitly preferred for easy local classroom/defense account editing).
- **Constraints:**
  - `static/app.js` must contain zero DSA implementations, zero search/sort/claim-matching algorithms, and zero seeded item data.
  - Private item secrets, drop-off codes, matcher `matched`/`missed` arrays, and reporter contact details must never be returned in public/student API responses.
  - All HTTP endpoints must validate input and return structured JSON errors (`400`/`401`/`403`/`404`) rather than crashing with `500`.

## Approaches Considered
1. **Selected — Pure Python Standard Library (`http.server` / `BaseHTTPRequestHandler`) + Local JSON Storage + Thin HTML/CSS/JS:** Zero installs (`pip`, `flask`, `fastapi`, `streamlit` are not installed on the target machine), runs immediately via `python3 app.py`, deploys cleanly to Vercel via `BaseHTTPRequestHandler`, and puts 100% of DSA and backend logic in Python.
2. **Rejected — FastAPI + Uvicorn:** Requires installing `fastapi`/`uvicorn` on every machine running the demo.
3. **Rejected — Flask / Streamlit:** Flask requires installing third-party packages with no edge over stdlib here; Streamlit disallows a custom HTML/CSS/JS frontend and cannot deploy to Vercel.

## Component Design

### 1. Python DSA Package (`backend/findr_dsa/`)
- `structures.py`: Keep `LinkedList`, `Queue`, `Stack`, `MinHeap`, `Trie`; add `HashTable(capacity=16)` using separate chaining (`_ChainNode`), djb2 hash, auto-resize when `size / len(buckets) > 0.75`, tracking `collisions`, `longest_chain()`, `bucket_sizes()`, `get/set/has/delete/keys/values/items`.
- `text.py`: Keep `normalize`, `tokenize`, `clean_tokens`, `levenshtein`, `word_similarity`; add `SYN_GROUPS`, `stem`, `with_synonyms`, `canon`, and `claim_match(secret, claimed) -> {score, matched, missed}`.
- `searching.py`, `sorting.py`, `benchmark.py`, `engine.py`: Keep all existing exports in `backend/findr_dsa/` and all tests in `backend/tests/test_dsa.py` + `test_benchmark_shape_and_ordering` intact. *(Author call: rewrite `backend/findr_api.py`, `backend/server.py`, and the HTTP integration tests in `backend/tests/test_benchmark_and_server.py` cleanly around `FindrStore`, removing Supabase/Index wiring while keeping `/api/lab/trace`, `/api/lab/benchmark`, `/api/lab/structures`, and `/api/item/<id>` as compatibility aliases.)*

### 2. Editable Accounts & Local Persistence (`backend/accounts.json`, `backend/data.json`, `backend/findr_store.py`)
- **`backend/accounts.json`** schema:
  ```json
  [
    { "username": "staff", "password": "2026", "name": "Front Desk", "student_id": "STAFF-01", "role": "staff" },
    { "username": "jamie", "password": "1234", "name": "Jamie Cruz", "student_id": "24-01234", "role": "student" }
  ]
  ```
  - Loaded into a `HashTable` keyed by lowercase `username` (and indexed by `student_id`).
  - Before auth operations, `AccountStore` checks `os.path.getmtime(path)` so manual edits to `backend/accounts.json` take effect immediately without restarting `python3 app.py`.
  - Default accounts seeded if `accounts.json` does not exist: `staff` (`2026`, role `staff`), `guard2` (`2026`, role `staff`), `jamie` (`1234`, `24-01234`, role `student`, has smart-match alerts ready), `ana` (`1234`, `24-00123`, role `student`, has a pending wallet claim), `marco` (`1234`, `24-02110`, role `student`).
  - Staff can list, create, edit (name, student_id, password, role), and delete accounts via `/api/accounts` (guarding against deleting the last remaining staff account or removing your own active staff role).
  - Students can sign up via `POST /api/auth/signup` (always `role="student"`, username/student_id uniqueness validated, password ≥ 4 chars).
- **`FindrStore` (`backend/findr_store.py`)**:
  - Thread-safe (`threading.RLock`), holds all domain state in `findr_dsa` structures:
    - `items: HashTable`, `categories: HashTable`, `gates: HashTable`, `codes: HashTable`, `attempts: HashTable`, `strikes: HashTable`, `title_groups: HashTable`, `vocab: HashTable`, `report_vocab: HashTable`, `alert_keys: HashTable`, `sessions: HashTable`, `history: HashTable` (maps `item_id -> Stack`), `undo_stack: Stack`, `trie: Trie`, `report_trie: Trie`, `by_time: list` (maintained sorted via `merge_sort` / `lower_bound`), `by_id: list` (maintained sorted via `merge_sort`), `audit_trail: LinkedList` (append-only custody entries), `telemetry: LinkedList` (capped at 80 live operations).
  - *(Author call — ID format:)* Items use formatted string IDs (`"I-0001"`..`"I-0060"`) alongside integer `num_id` (`1..60`) for `by_id` sorting and binary/jump/linear search; lookup/trace endpoints accept either `"I-0004"` or `"4"`.
  - Live `pending_queue(gate)` and `claim_queue()` build and return FIFO `Queue`s; `retention_queue()` builds a `MinHeap(key=lambda x: x["found_at"])` so oldest unclaimed items pop first (`process_oldest()` pops the heap minimum!).
  - Persists JSON snapshot to `backend/data.json` (atomic temp-file rename when writable) on every mutation, and reloads cleanly on startup (rebuilding every `HashTable`, `Trie`, `Stack`, `LinkedList`, and sorted array). On first run (missing `data.json`) or `reset_demo()`, seeds the 60-item + 18-report catalog with Wikimedia Commons photo URLs.
  - All operations record telemetry entries (`SEARCH`, `SUGGEST`, `TYPO_FIX`, `ITEM_LOGGED`, `ITEM_VERIFIED`, `PENDING_REJECTED`, `CLAIM_CHECK`, `CLAIM_APPROVED`, `CLAIM_REJECTED`, `RETENTION_SWEEP`, `ITEM_ARCHIVED`, `UNDO`, `REPORT_FILED`, `REPORT_CLOSED`, `ACCOUNT_UPDATED`) into `telemetry`.

### 3. Pure-Python HTTP API & Static File Server (`backend/findr_api.py`, `app.py`, `backend/server.py`, `api/index.py`)
- Serves static assets from `static/` (`/`, `/index.html`, `/style.css`, `/app.js`) with path-traversal protection and proper `Content-Type` headers.
- Session token passed via `X-Findr-Token` header (stored in browser `sessionStorage`/`localStorage` only as an opaque token string). *(Author call — Vercel ephemeral fallback & sessions:)* Sessions are stored in `sessions: HashTable` (supporting explicit logout revocation) with an HMAC-signed token payload (using stdlib `hmac` + `FINDR_SECRET` or deterministic fallback key) so if a Vercel serverless instance cold-starts on ephemeral `/tmp/findr_*.json`, valid account tokens re-hydrate smoothly instead of randomly `401`ing; cold starts on Vercel re-seed default data since external DBs are out of scope.
- Endpoints:
  - `GET /api/health`, `GET /api/bootstrap`
  - `POST /api/auth/login`, `POST /api/auth/signup`, `POST /api/auth/logout`
  - `GET /api/accounts`, `POST /api/accounts`, `PUT /api/accounts/<username>`, `DELETE /api/accounts/<username>` (staff only)
  - `GET /api/search` (returns Found items + public Missing reports + metrics + category counts), `GET /api/suggest`, `GET /api/items/<id>` (alias `/api/item/<id>`), `GET /api/items/<id>/lookalikes`
  - `POST /api/items` (student self-service -> drop-off code; staff -> straight to `UNCLAIMED`), `POST /api/claims`, `POST /api/reports`, `POST /api/reports/<id>/close`, `GET /api/activity`
  - `GET /api/desk`, `POST /api/desk/receive`, `POST /api/desk/reject-pending`, `POST /api/desk/claims/<id>/approve`, `POST /api/desk/claims/<id>/reject`, `POST /api/desk/undo`
  - `GET /api/cleanup`, `POST /api/cleanup/retention`, `POST /api/cleanup/archive`, `POST /api/cleanup/process-oldest`
  - `GET /api/audit`
  - `GET /api/pulse/state`, `GET /api/pulse/trace-items`, `GET /api/pulse/benchmark`, `GET /api/pulse/structures` (plus `/api/lab/trace`, `/api/lab/benchmark`, `/api/lab/structures` aliases)
  - `POST /api/reset` *(Author call — staff only:)* requires a staff `X-Findr-Token` (`401`/`403` for guests/students), re-seeds the 60 demo items & 18 missing reports, preserves the caller's active staff session and `backend/accounts.json`.
- `vercel.json`: Routes `/api/(.*)` to `api/index.py` and serves `static/` as static files (`outputDirectory: "static"` or handled by `api/index.py`).

### 4. Thin UI-Only Frontend (`static/index.html`, `static/style.css`, `static/app.js`)
- Preserves FINDr's exact visual identity (manila paper, claim tags, rubber stamps, locker green, stamp red, dark mode, responsive cards, resilient photo `error` fallback to `.tile`).
- Views:
  - **Search** (All / Held at Security / Reported Missing toggle, autocomplete dropdown, category chips, gate/time/sort/window-algorithm filters, lookalike compare modal, photo zoom modal, claim modal, "Trace in Pulse" button).
  - **Report Missing**, **I Found Something** (with pre-fill from Missing posts), **My Activity** (smart-match alerts, claims, turned-in codes).
  - **Front Desk**, **Log an Item**, **Cleanup**, **Audit Log**, **Accounts** (staff account editor synced with `backend/accounts.json`).
  - **System Pulse** (100% live from Python `/api/pulse/*`): Live Activity Stream across all tabs, Real-Inventory Linear vs. Jump vs. Binary visualizer + Date-Window comparison, Multi-Size Speed Benchmark table + log-scale chart, **Algorithm Trade-offs & Justification** card (Linear vs. Jump vs. Binary vs. Hash Table), and Live Python Data Structures Inspector (`Trie`, `HashTable`, `Queues`, `MinHeap`, `Stacks`/`LinkedList`).

### 5. What's Left to the Builder
- Exact CSS spacing/typography polish for the new Staff Accounts panel and Trade-offs card, matching existing `style.css` tokens.
- Exact HTTP request body size cap (e.g., 2 MB max so uploaded JPEG base64 thumbnails succeed while preventing memory abuse) and exact `unittest` / `pytest`-compatible test structure inside `backend/tests/`.
