# Pure-Python FINDr Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild FINDr as a 100% pure-Python standard-library web application with local JSON persistence, editable `backend/accounts.json` login accounts, all 60 campus items + 18 missing reports, live Python-backed System Pulse, and a thin HTML/CSS/JS UI-only frontend.

**Architecture:** All Data Structures & Algorithms live exclusively in `backend/findr_dsa/` (`HashTable`, `Trie`, `LinkedList`, `Queue`, `Stack`, `MinHeap`, `searching`, `sorting`, `text`, `benchmark`). `backend/findr_store.py` owns all domain state, auth/accounts, smart matching, telemetry, and atomic local JSON persistence (`backend/data.json` + hot-reloaded `backend/accounts.json`). `backend/findr_api.py` + root `app.py` (and Vercel `api/index.py`) serve `/api/*` JSON routes and static assets from `static/` (`index.html`, `style.css`, thin UI-only `app.js`).

**Tech Stack:** Python 3.9+ standard library (`http.server`, `json`, `hmac`, `hashlib`, `base64`, `secrets`, `threading`, `pathlib`, `urllib`), vanilla HTML5, CSS3, and thin UI-only ES2020 JavaScript (`fetch`).

**Spec:** `docs/superpowers/specs/2026-11-29-pure-python-findr-design.md`

## Global Constraints

- Zero external Python packages (no `pip install`) and zero Node/npm build tooling.
- `static/app.js` must contain zero DSA classes, zero search/sort/matching logic, and zero demo item arrays.
- `backend/accounts.json` stays plain, human-editable JSON and hot-reloads on disk edits (`os.path.getmtime`).
- Private `secret`, drop-off `code`, claim `matched`/`missed`, and reporter `contact`/`owner_id` never leak to anonymous visitors or other students.
- `POST /api/reset` is staff-only (`401`/`403` otherwise), preserves the caller's active staff session, and leaves `backend/accounts.json` intact.
- Keep `backend/findr_dsa/` exports and `backend/tests/test_dsa.py` intact; preserve `/api/lab/*` and `/api/item/<id>` route aliases.

## Review Focus

1. **Hot-editing `backend/accounts.json` while server is running:** Modifying a password or adding an account directly on disk is picked up on the next login/auth request via mtime check without restarting `python3 app.py` (tested in `test_store.py`).
2. **Preventing staff lockout on account management:** Deleting the last staff account or demoting the only/current staff user returns HTTP 400 and preserves staff access (tested in `test_store.py` and `test_benchmark_and_server.py`).
3. **Read-only filesystem / Vercel ephemeral fallback + HMAC token hydration:** When `backend/` is read-only or a new `FindrStore` instance starts with an existing signed token, valid account tokens re-hydrate into `sessions: HashTable` unless explicitly logged out, and storage gracefully falls back to `/tmp` (tested in `test_store.py`).
4. **Static file path traversal & oversized POST payload protection:** Requests like `/../../etc/passwd` return `404` and oversized bodies (>2 MB) or invalid JSON return `400`/`413` JSON rather than crashing (tested in `test_benchmark_and_server.py`).
5. **Broken/offline item photos & CSS `[hidden]` override:** `static/style.css` defines `[hidden] { display: none !important; }` and `static/app.js` swaps failed `<img>` elements to the `.tile` badge cleanly without breaking the card or zoom modal (verified in end-to-end UI check).

---

### Task 1: Add `HashTable`, Synonyms & `claim_match` to `backend/findr_dsa/`

**Files:**
- Modify: `backend/findr_dsa/structures.py`, `backend/findr_dsa/text.py`, `backend/findr_dsa/__init__.py`
- Test: `backend/tests/test_dsa.py`

**Interfaces:**
- Produces in `findr_dsa`:
  - `HashTable(capacity=16)` with `set(k, v)`, `get(k, default=None)`, `has(k)`, `delete(k) -> bool`, `__len__()`, `__contains__()`, `keys()`, `values()`, `items()`, `collisions`, `buckets_count`, `longest_chain() -> int`, `bucket_sizes() -> List[int]`.
  - `SYN_GROUPS`, `stem(word)`, `with_synonyms(tokens)`, `canon(token)`, `claim_match(secret, claimed) -> {"score": float, "matched": List[str], "missed": List[str]}`.

- [ ] **Step 1: Add failing tests in `backend/tests/test_dsa.py`** for `HashTable` (insert/update/delete/resize/chaining/bucket_sizes), `with_synonyms` / `canon` (Filipino `"payong"` <-> `"umbrella"`, `"hydroflask"` <-> `"tumbler"`), and `claim_match` (typo tolerance, stopword filtering, empty secret).
- [ ] **Step 2: Run Python test suite to verify RED failures.**
- [ ] **Step 3: Implement `HashTable` in `structures.py`, synonym/claim helpers in `text.py`, and export them in `__init__.py`.**
- [ ] **Step 4: Run Python test suite to verify GREEN.**

---

### Task 2: Build Editable `AccountStore` & Pure-Python `FindrStore` with 60 Items & 18 Missing Reports

**Files:**
- Create: `backend/seed_data.py`, `backend/findr_store.py`, `backend/accounts.json`, `backend/tests/test_store.py`

**Interfaces:**
- Consumes Task 1: `HashTable`, `Trie`, `LinkedList`, `Queue`, `Stack`, `MinHeap`, `merge_sort`, `searching`, `text`, `benchmark`.
- Produces in `backend/findr_store.py`:
  - `CATEGORIES`, `GATES`, `STATUS`, `LABEL`, `AccountStore(path)`, `FindrStore(data_path=None, accounts_path=None, clock=None, rng=None, secret=None)`.
  - Methods: `login(username, password)`, `signup(username, password, name, student_id)`, `logout(token)`, `session(token)`, `list_accounts(token)`, `upsert_account(token, data)`, `delete_account(token, username)`, `bootstrap(token)`, `search(...)`, `search_missing(...)`, `suggest(text, limit=6, silent=False)`, `get_item(item_id, staff=False)`, `lookalikes(item_id)`, `create_found_item(token, data)`, `pending_queue(gate="")`, `receive_item(token, id_or_code, secret=None)`, `reject_pending(token, item_id, reason="")`, `submit_claim(token, item_id, details, contact="")`, `claim_queue()`, `approve_claim(token, claim_id)`, `reject_claim(token, claim_id, reason="")`, `set_retention(token, days)`, `retention_queue(limit=60)`, `sweep_retention()`, `archive_item(token, item_id, disposition)`, `process_oldest(token, disposition)`, `undo_peek()`, `undo(token)`, `item_history(item_id)`, `audit_log(item_id="", action="")`, `create_report(token, data)`, `close_report(token, report_id)`, `my_activity(token)`, `trace_inventory(target_id=None, miss=False, low=None, high=None)`, `pulse_snapshot()`, `reset_demo(token)`.

- [ ] **Step 1: Write failing tests in `backend/tests/test_store.py`** covering accounts hot-reload, signup/login/logout, HMAC token re-hydration, last-staff protection, 60-item + 18-report seed invariants across all 11 categories, Found + public Missing search privacy, claim verification + 3-attempt lockout, drop-off queue + strikes, MinHeap retention cleanup, Stack undo rollback, idempotent `close_report`, live `telemetry` + `trace_inventory` + `pulse_snapshot`, JSON persistence round-trip, and staff-only `reset_demo`.
- [ ] **Step 2: Run `test_store.py` to verify RED failure (`ModuleNotFoundError`).**
- [ ] **Step 3: Implement `backend/seed_data.py`, default `backend/accounts.json`, and `backend/findr_store.py`.**
- [ ] **Step 4: Run `test_dsa.py` + `test_store.py` to verify GREEN.**

---

### Task 3: Pure-Python HTTP API, Root `app.py`, `backend/server.py`, and Vercel `api/index.py`

**Files:**
- Create: `app.py`
- Modify: `backend/findr_api.py`, `backend/server.py`, `api/index.py`, `vercel.json`, `backend/tests/test_benchmark_and_server.py`

**Interfaces:**
- Consumes Task 2: `FindrStore`, `benchmark.run_benchmark`, `searching.run`.
- Produces HTTP API (`ApiHandler`) serving `static/` (`/` -> `static/index.html`, `/style.css`, `/app.js`) and all `/api/*` endpoints (`GET`/`POST`/`PUT`/`DELETE`/`OPTIONS`).

- [ ] **Step 1: Update `backend/tests/test_benchmark_and_server.py`** with failing HTTP integration tests for auth, account CRUD, search (Found + Missing), item lookup (`I-0004` and `4`), report filing/closing, self-service intake + code confirm, claim verification + approve/reject, undo, cleanup, audit, System Pulse (`/api/pulse/state`, `/api/pulse/trace-items`, `/api/pulse/benchmark`, `/api/pulse/structures`), staff-only `/api/reset`, path traversal `404`, bad JSON `400`, oversized payload `413`, and 6-thread concurrency.
- [ ] **Step 2: Run `test_benchmark_and_server.py` to verify RED failures.**
- [ ] **Step 3: Implement `backend/findr_api.py`, `app.py`, `backend/server.py`, `api/index.py`, and `vercel.json`.**
- [ ] **Step 4: Run all Python tests (`test_dsa.py`, `test_store.py`, `test_benchmark_and_server.py`) to verify GREEN.**

---

### Task 4: Thin Static HTML/CSS/JS Frontend (`static/`) & Clean Legacy JS Backend / Node / Supabase Files

**Files:**
- Create: `static/index.html`, `static/style.css`, `static/app.js`
- Modify: `.gitignore`, `README.md`
- Delete: `dsa.js`, `dsa.test.js`, `store.js`, `store.test.js`, `supabase.js`, `build.js`, `package.json`, `package-lock.json`, `findr.html`, `artifact.html`, `smoke.js`, `dist/`, `supabase/`, `backend/demo_items.json`

**Interfaces:**
- Consumes Task 3 HTTP API exclusively via `fetch("/api/...")`.

- [ ] **Step 1: Write `static/index.html`, `static/style.css` (with `[hidden] { display: none !important; }`, accessible tabs, cards, dark mode), and thin UI-only `static/app.js` (including Staff Accounts tab + System Pulse with Trade-offs & Justification card).**
- [ ] **Step 2: Remove legacy JS backend/DSA, Node build, and Supabase files; update `.gitignore` and `README.md`.**
- [ ] **Step 3: Run syntax/guardrail check confirming `static/app.js` parses cleanly and contains zero DSA/storage logic, and run live end-to-end HTTP + UI smoke walkthrough against `python3 app.py`.**

---

### Task 5: Full Verification Suite & Final Independent Review

- [ ] **Step 1: Run complete Python test suite + live server HTTP walkthrough.**
- [ ] **Step 2: Dispatch fresh Pro code reviewer subagent (`code-reviewer.md`), fix any Critical/Important issues via TDD, re-verify 100% green, and clean up `.superpowers/sdd/`.**
