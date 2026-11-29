"""Pure-Python FINDr domain store and editable AccountStore.

Every data structure and algorithm runs exclusively on `findr_dsa`:
    HashTable   items, categories, gates, drop-off codes, sessions, strikes, accounts, vocab
    Trie        keyword/prefix search and autocomplete for held items and missing reports
    Queue       FIFO pending drop-offs and claims waiting for staff review (backed by LinkedList)
    Stack       global staff undo stack and per-item custody transition stacks
    MinHeap     retention priority queue ranking oldest unclaimed items first
    LinkedList  append-only chain-of-custody audit log and live System Pulse telemetry stream
    MergeSort   maintains sorted item arrays and orders search/lookalike/missing results
    Searching   linear, jump, and binary search + binary/linear time-window range queries
    Levenshtein dynamic programming for typo correction and private claim verification
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import random
import re
import secrets
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from findr_dsa import (HashTable, LinkedList, MATCH_STOPWORDS, MinHeap, Queue, Stack, Trie, canon, claim_match,
                       clean_tokens, lower_bound, merge_sort, normalize, range_search_binary, range_search_linear,
                       tokenize, with_synonyms, word_similarity)
from findr_dsa import searching
from seed_data import (DEFAULT_ACCOUNTS, SEED_ARCHIVED_ITEMS, SEED_MISSING_REPORTS, SEED_PENDING_ITEMS,
                       SEED_STAFF_ITEMS, WM)

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA_PATH = os.path.join(HERE, "data.json")
DEFAULT_ACCOUNTS_PATH = os.path.join(HERE, "accounts.json")

MIN = 60_000
HOUR = 3_600_000
DAY = 86_400_000

STATUS = {
    "PENDING": "PENDING_DROPOFF",
    "UNCLAIMED": "UNCLAIMED",
    "CLAIM_PENDING": "CLAIM_PENDING",
    "CLAIMED": "CLAIMED",
    "ARCHIVED": "ARCHIVED",
}
LABEL = {
    "PENDING_DROPOFF": "Pending Drop-Off",
    "UNCLAIMED": "Unclaimed",
    "CLAIM_PENDING": "Claim Pending",
    "CLAIMED": "Claimed",
    "ARCHIVED": "Archived",
}
ALLOWED = {
    "PENDING_DROPOFF": ["UNCLAIMED", "ARCHIVED"],
    "UNCLAIMED": ["CLAIM_PENDING", "ARCHIVED"],
    "CLAIM_PENDING": ["CLAIMED", "UNCLAIMED"],
    "CLAIMED": ["ARCHIVED"],
    "ARCHIVED": [],
}
CATEGORIES = [
    ("bags", "Bags"),
    ("electronics", "Electronics"),
    ("wallets", "Wallets & Cards"),
    ("ids", "IDs"),
    ("keys", "Keys"),
    ("clothing", "Clothing"),
    ("umbrellas", "Umbrellas"),
    ("bottles", "Bottles"),
    ("stationery", "Books & Stationery"),
    ("accessories", "Accessories"),
    ("other", "Other"),
]
GATES = [
    ("g-main", "Main Gate"),
    ("g-eng", "Engineering Gate"),
    ("g-lib", "Library Entrance"),
    ("g-gym", "Gymnasium Gate"),
]

MATCH_THRESHOLD = 0.55
CLAIM_PASS = 0.50
FIX_THRESHOLD = 0.75
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
MAX_TELEMETRY = 80
USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,24}$")
STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9-]{4,16}$")


def _atomic_write_json(path: str, payload: Any) -> str:
    """Write JSON atomically; falls back to /tmp when the project directory is read-only (e.g. Vercel)."""
    raw = json.dumps(payload, indent=2)

    def _write_atomic(target: str) -> str:
        parent = os.path.dirname(os.path.abspath(target))
        os.makedirs(parent, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".findr_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(raw)
            os.replace(tmp, target)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        return target

    try:
        return _write_atomic(path)
    except OSError:
        fallback = os.path.join(tempfile.gettempdir(), "findr_" + os.path.basename(path))
        return _write_atomic(fallback)


def _finite_int(val: Any, default: int, label: str) -> int:
    if val is None or val == "":
        return default
    if isinstance(val, bool) or not isinstance(val, (int, float, str)):
        raise ValueError(f"{label} must be a valid number.")
    try:
        num = float(val)
    except (ValueError, TypeError):
        raise ValueError(f"{label} must be a valid number.") from None
    if not math.isfinite(num):
        raise ValueError(f"{label} must be a finite number.")
    return int(round(num))


def _validate_photo(val: Any) -> Optional[str]:
    if val is None or val == "":
        return None
    if not isinstance(val, str):
        raise ValueError("Photo must be an image URL or data URL.")
    s = val.strip()
    if len(s) > 2_000_000:
        raise ValueError("Photo is too large.")
    if not (s.startswith("https://") or s.startswith("data:image/")):
        raise ValueError("Photo must use an https:// or data:image/ URL.")
    return s


def _pw_tag(password: str) -> str:
    return hashlib.sha256(str(password or "").encode("utf-8")).hexdigest()[:12]


def _load_or_create_secret(data_path: Optional[str]) -> bytes:
    env_sec = os.environ.get("FINDR_SECRET")
    if env_sec:
        return env_sec.encode("utf-8")
    candidates = []
    if data_path:
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(data_path)), ".findr_secret"))
    candidates.append(os.path.join(tempfile.gettempdir(), ".findr_secret"))
    for p in candidates:
        try:
            if os.path.isfile(p):
                with open(p, encoding="utf-8") as f:
                    val = f.read().strip()
                if len(val) >= 16:
                    return val.encode("utf-8")
        except OSError:
            continue
    fresh = secrets.token_hex(32)
    for p in candidates:
        try:
            parent = os.path.dirname(os.path.abspath(p))
            os.makedirs(parent, exist_ok=True)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(fresh)
            return fresh.encode("utf-8")
        except OSError:
            continue
    return fresh.encode("utf-8")


def _num_id(raw: Any) -> int:
    if isinstance(raw, int):
        return raw
    digits = re.sub(r"\D+", "", str(raw or ""))
    return int(digits) if digits else 0


def _fmt_item_id(n: int) -> str:
    return f"I-{n:04d}"


def _looks_spammy(text: str) -> bool:
    t = str(text or "")
    if re.search(r"(.)\1{5,}", t):
        return True
    if re.search(r"https?://|www\.|\.com\b", t, re.IGNORECASE):
        return True
    letters = re.sub(r"[^a-zA-Z]", "", t)
    if len(letters) >= 6 and not re.search(r"[aeiouAEIOU]", letters):
        return True
    return False


# --------------------------------------------------------------------------- Editable Account Store
class AccountStore:
    """Manages editable login accounts in `backend/accounts.json` backed by a HashTable.

    Hot-reloads automatically whenever `accounts.json` is edited on disk.
    """

    def __init__(self, path: str = DEFAULT_ACCOUNTS_PATH):
        self.path = path
        self._mtime: float = -1.0
        self.by_username = HashTable(32)
        self.by_student_id = HashTable(32)
        self._order: List[str] = []
        self._load_or_init()

    def _load_or_init(self) -> None:
        fallback = os.path.join(tempfile.gettempdir(), "findr_" + os.path.basename(self.path))
        if not os.path.isfile(self.path):
            if os.path.isfile(fallback):
                self.path = fallback
            else:
                self.path = _atomic_write_json(self.path, DEFAULT_ACCOUNTS)
        self.reload(force=True)

    def reload(self, force: bool = False) -> None:
        try:
            st = os.stat(self.path)
            mtime = st.st_mtime
        except OSError:
            return
        if not force and mtime == self._mtime:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                rows = json.load(f)
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(rows, list):
            return
        ht = HashTable(max(16, len(rows) * 2))
        by_sid = HashTable(max(16, len(rows) * 2))
        order: List[str] = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            uname = str(r.get("username") or "").strip().lower()
            if not uname:
                continue
            acc = {
                "username": uname,
                "password": str(r.get("password") or ""),
                "name": str(r.get("name") or uname).strip(),
                "student_id": str(r.get("student_id") or r.get("studentId") or uname.upper()).strip(),
                "role": "staff" if str(r.get("role") or "").lower() == "staff" else "student",
            }
            if not ht.has(uname):
                order.append(uname)
            ht.set(uname, acc)
            by_sid.set(acc["student_id"].upper(), uname)
        self.by_username = ht
        self.by_student_id = by_sid
        self._order = order
        self._mtime = mtime

    def _save(self) -> None:
        rows = [self.by_username.get(u) for u in self._order if self.by_username.has(u)]
        self.path = _atomic_write_json(self.path, rows)
        try:
            self._mtime = os.stat(self.path).st_mtime
        except OSError:
            pass

    def all_accounts(self) -> List[dict]:
        self.reload()
        return [dict(self.by_username.get(u)) for u in self._order if self.by_username.has(u)]

    def get(self, username: str) -> Optional[dict]:
        self.reload()
        acc = self.by_username.get(str(username or "").strip().lower())
        return dict(acc) if acc else None

    def verify(self, username: str, password: str) -> dict:
        acc = self.get(username)
        if not acc or acc["password"] != str(password or ""):
            raise PermissionError("Invalid username or password.")
        return acc

    def _validate(self, username: str, password: str, name: str, student_id: str, role: str) -> dict:
        uname = str(username or "").strip().lower()
        pw = str(password or "")
        nm = str(name or "").strip()
        sid = str(student_id or "").strip()
        rl = "staff" if str(role or "").lower() == "staff" else "student"
        if not USERNAME_RE.match(uname):
            raise ValueError("Username must be 3-24 characters (letters, digits, dot, dash, underscore).")
        if len(pw) < 4 or len(pw) > 64:
            raise ValueError("Password must be 4-64 characters.")
        if len(nm) < 2 or len(nm) > 60:
            raise ValueError("Full name must be 2-60 characters.")
        if not STUDENT_ID_RE.match(sid):
            raise ValueError("Student / staff ID must be 4-16 letters, digits, or dashes.")
        return {"username": uname, "password": pw, "name": nm, "student_id": sid, "role": rl}

    def signup(self, username: str, password: str, name: str, student_id: str) -> dict:
        self.reload()
        acc = self._validate(username, password, name, student_id, "student")
        if self.by_username.has(acc["username"]):
            raise ValueError(f"Username '{acc['username']}' is already taken.")
        sid_key = acc["student_id"].upper()
        if sid_key.startswith("STAFF-"):
            raise ValueError("That ID prefix is reserved for campus security staff.")
        if self.by_student_id.has(sid_key):
            raise ValueError(f"Student ID '{acc['student_id']}' is already registered.")
        self.by_username.set(acc["username"], acc)
        self.by_student_id.set(sid_key, acc["username"])
        self._order.append(acc["username"])
        self._save()
        return dict(acc)

    def upsert(
        self,
        data: dict,
        actor_username: Optional[str] = None,
        create_only: bool = False,
        update_only: bool = False,
    ) -> dict:
        self.reload()
        uname = str(data.get("username") or "").strip().lower()
        existing = self.by_username.get(uname)
        if create_only and existing is not None:
            raise ValueError(f"Username '{uname}' already exists.")
        if update_only and existing is None:
            raise KeyError(f"Account '{uname}' not found.")
        pw = data.get("password")
        if (pw is None or pw == "") and existing is not None and not create_only:
            pw = existing["password"]
        raw_name = data["name"] if "name" in data else (existing["name"] if existing else "")
        if "student_id" in data:
            raw_sid = data["student_id"]
        elif "studentId" in data:
            raw_sid = data["studentId"]
        else:
            raw_sid = existing["student_id"] if existing else ""
        raw_role = data["role"] if "role" in data else (existing["role"] if existing else "student")
        acc = self._validate(uname, pw, raw_name, raw_sid, raw_role)
        sid_key = acc["student_id"].upper()
        sid_owner = self.by_student_id.get(sid_key)
        if sid_owner is not None and sid_owner != acc["username"]:
            raise ValueError(f"Student / staff ID '{acc['student_id']}' is already assigned to another account.")
        # Protect against demoting the last remaining staff account or self-demotion
        if existing and existing["role"] == "staff" and acc["role"] != "staff":
            staff_count = sum(1 for a in self.all_accounts() if a["role"] == "staff")
            if staff_count <= 1:
                raise ValueError("Cannot demote the last remaining staff account.")
            if actor_username and uname == actor_username.lower():
                raise ValueError("You cannot remove staff privileges from your own active account.")
        if existing and existing["student_id"].upper() != sid_key:
            self.by_student_id.delete(existing["student_id"].upper())
        if not existing:
            self._order.append(acc["username"])
        self.by_username.set(acc["username"], acc)
        self.by_student_id.set(sid_key, acc["username"])
        self._save()
        return dict(acc)

    def delete(self, username: str, actor_username: Optional[str] = None) -> bool:
        self.reload()
        uname = str(username or "").strip().lower()
        existing = self.by_username.get(uname)
        if not existing:
            raise ValueError(f"Account '{uname}' not found.")
        if actor_username and uname == actor_username.lower():
            raise ValueError("You cannot delete the account you are currently signed in with.")
        if existing["role"] == "staff":
            staff_count = sum(1 for a in self.all_accounts() if a["role"] == "staff")
            if staff_count <= 1:
                raise ValueError("Cannot delete the last remaining staff account.")
        self.by_username.delete(uname)
        self.by_student_id.delete(existing["student_id"].upper())
        self._order = [u for u in self._order if u != uname]
        self._save()
        return True


# --------------------------------------------------------------------------- Pure-Python FINDr Store
class FindrStore:
    def __init__(
        self,
        data_path: Optional[str] = DEFAULT_DATA_PATH,
        accounts_path: str = DEFAULT_ACCOUNTS_PATH,
        clock: Optional[Callable[[], int]] = None,
        rng: Optional[random.Random] = None,
        secret: Optional[str] = None,
        auto_seed: bool = True,
    ):
        self._lock = threading.RLock()
        self.data_path = data_path
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.rng = rng or random.Random()
        self._hmac_key = secret.encode("utf-8") if secret else _load_or_create_secret(data_path)
        self.accounts = AccountStore(accounts_path)
        self.sessions = HashTable(32)
        self.revoked = HashTable(32)
        self.telemetry = LinkedList()
        self.telemetry_seq = 0
        self.last_focus_item_id: Optional[str] = None
        self._quiet = False
        self._reset_memory()
        loaded = False
        if self.data_path:
            self._quiet = True
            try:
                loaded = self._load_disk()
            finally:
                self._quiet = False
        if loaded:
            self.sweep_retention()
        elif auto_seed:
            self.seed_demo()

    def now(self) -> int:
        return int(self.clock())

    def _reset_memory(self) -> None:
        self.items = HashTable(64)
        self.categories = HashTable(16)
        self.gates = HashTable(8)
        self.codes = HashTable(64)
        self.attempts = HashTable(16)
        self.strikes = HashTable(16)
        self.title_groups = HashTable(64)
        self.vocab = HashTable(128)
        self.report_vocab = HashTable(128)
        self.alert_keys = HashTable(32)
        self.history = HashTable(64)       # item_id -> Stack of transition dicts
        self.undo_stack = Stack(limit=128) # global LIFO of item_ids
        self.trie = Trie()                 # searchable held items
        self.report_trie = Trie()          # open missing-item reports
        self.by_time: List[dict] = []      # all items sorted ascending by foundAt
        self.by_id: List[dict] = []        # searchable items sorted ascending by num_id
        self.reports: List[dict] = []
        self.claims: List[dict] = []
        self.alerts: List[dict] = []
        self.audit_trail = LinkedList()    # append-only custody log
        self.settings = {"retentionDays": 30}
        self.seq = {"item": 0, "report": 0, "claim": 0, "alert": 0, "audit": 0}
        for cid, label in CATEGORIES:
            self.categories.set(cid, {"id": cid, "label": label, "count": 0})
        for gid, name in GATES:
            self.gates.set(gid, {"id": gid, "name": name})

    # ------------------------------------------------------------------ telemetry
    def _record(self, tab: str, op: str, dsa: str, summary: str, metrics: Optional[dict] = None) -> None:
        if self._quiet:
            return
        self.telemetry_seq += 1
        self.telemetry.append({
            "seq": self.telemetry_seq,
            "at": self.now(),
            "tab": tab,
            "op": op,
            "dsa": dsa,
            "summary": summary,
            "metrics": metrics or {},
        })
        while len(self.telemetry) > MAX_TELEMETRY:
            self.telemetry.pop_front()

    def telemetry_log(self, limit: int = 40) -> List[dict]:
        with self._lock:
            rows = self.telemetry.to_list()
            return list(reversed(rows[-max(1, limit):]))

    # ------------------------------------------------------------------ persistence
    def _save_disk(self) -> None:
        if not self.data_path:
            return
        snap = {
            "v": 2,
            "items": [{k: v for k, v in it.items() if not k.startswith("_")} for it in self.items.values()],
            "reports": self.reports,
            "claims": self.claims,
            "alerts": self.alerts,
            "audit": self.audit_trail.to_list(),
            "history": [[k, list(reversed(self.history.get(k).to_list()))] for k in self.history.keys()],
            "undo": list(reversed(self.undo_stack.to_list())),
            "attempts": [[k, self.attempts.get(k)] for k in self.attempts.keys()],
            "strikes": [[k, self.strikes.get(k)] for k in self.strikes.keys()],
            "revoked": [[k, self.revoked.get(k)] for k in self.revoked.keys() if self.now() - (self.revoked.get(k) or 0) < 8 * DAY],
            "settings": self.settings,
            "seq": self.seq,
        }
        self.data_path = _atomic_write_json(self.data_path, snap)

    def _load_disk(self) -> bool:
        path = self.data_path
        fallback = os.path.join(tempfile.gettempdir(), "findr_" + os.path.basename(path))
        if not os.path.isfile(path) and os.path.isfile(fallback):
            path = fallback
            self.data_path = fallback
        if not os.path.isfile(path):
            return False
        try:
            with open(path, encoding="utf-8") as f:
                snap = json.load(f)
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(snap, dict) or snap.get("v") not in (1, 2):
            return False
        self._reset_memory()
        self.settings = snap.get("settings", {"retentionDays": 30})
        self.seq = snap.get("seq", self.seq)
        self.reports = snap.get("reports", [])
        self.claims = snap.get("claims", [])
        self.alerts = snap.get("alerts", [])
        for entry in snap.get("audit", []):
            self.audit_trail.append(entry)
        for it in snap.get("items", []):
            self._ingest_item(it)
        self._rebuild_by_id()
        for k, arr in snap.get("history", []):
            st = Stack(limit=64)
            for e in arr:
                st.push(e)
            self.history.set(k, st)
        for item_id in snap.get("undo", []):
            self.undo_stack.push(item_id)
        for k, v in snap.get("attempts", []):
            self.attempts.set(k, v)
        for k, v in snap.get("strikes", []):
            self.strikes.set(k, v)
        for k, v in snap.get("revoked", []):
            if self.now() - (v or 0) < 8 * DAY:
                self.revoked.set(k, v)
        for r in self.reports:
            if r.get("status") == "OPEN":
                self._index_report(r)
        for a in self.alerts:
            self.alert_keys.set(f"{a['reportId']}|{a['itemId']}", a["id"])
        return True

    # ------------------------------------------------------------------ auth & sessions
    def _sign_token(self, acc: dict) -> str:
        payload = json.dumps({
            "u": acc["username"],
            "r": acc["role"],
            "p": _pw_tag(acc["password"]),
            "exp": self.now() + 7 * DAY,
            "j": secrets.token_hex(8),
        }, separators=(",", ":")).encode("utf-8")
        b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
        sig = hmac.new(self._hmac_key, b64.encode("ascii"), hashlib.sha256).hexdigest()[:32]
        return f"{b64}.{sig}"

    def _verify_token(self, token: str) -> Optional[dict]:
        if not token or "." not in token or self.revoked.has(token):
            return None
        b64, sig = token.rsplit(".", 1)
        expected = hmac.new(self._hmac_key, b64.encode("ascii"), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            pad = "=" * (-len(b64) % 4)
            claims = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        except Exception:
            return None
        if not isinstance(claims, dict):
            return None
        if int(claims.get("exp") or 0) <= self.now():
            return None
        return claims

    def _make_session(self, acc: dict, token: Optional[str] = None, exp: Optional[int] = None) -> dict:
        tok = token or self._sign_token(acc)
        s = {
            "token": tok,
            "username": acc["username"],
            "name": acc["name"],
            "studentId": acc["student_id"],
            "role": acc["role"],
            "at": self.now(),
            "submissions": [],
            "_pwTag": _pw_tag(acc["password"]),
            "_exp": exp or (self.now() + 7 * DAY),
        }
        self.sessions.set(tok, s)
        return s

    def _public_session(self, s: dict) -> dict:
        return {k: v for k, v in s.items() if k != "submissions" and not k.startswith("_")}

    def login(self, username: str, password: str) -> dict:
        with self._lock:
            acc = self.accounts.verify(username, password)
            s = self._make_session(acc)
            return self._public_session(s)

    def signup(self, username: str, password: str, name: str, student_id: str) -> dict:
        with self._lock:
            acc = self.accounts.signup(username, password, name, student_id)
            s = self._make_session(acc)
            self._record("auth", "ACCOUNT_CREATED", "Accounts HashTable", "Registered new student account")
            return self._public_session(s)

    def logout(self, token: Optional[str]) -> None:
        with self._lock:
            if token:
                self.sessions.delete(token)
                self.revoked.set(token, self.now())
                self._save_disk()

    def session(self, token: Optional[str]) -> Optional[dict]:
        with self._lock:
            if not token or self.revoked.has(token):
                return None
            cached = self.sessions.get(token)
            if cached:
                if cached.get("_internal"):
                    return cached
                acc = self.accounts.get(cached["username"])
                if not acc or cached.get("_pwTag") != _pw_tag(acc["password"]) or cached.get("_exp", 0) <= self.now():
                    self.sessions.delete(token)
                    return None
                cached["name"] = acc["name"]
                cached["studentId"] = acc["student_id"]
                cached["role"] = acc["role"]
                return cached
            claims = self._verify_token(token)
            if not claims:
                return None
            acc = self.accounts.get(claims.get("u", ""))
            if not acc or claims.get("p") != _pw_tag(acc["password"]):
                return None
            return self._make_session(acc, token=token, exp=int(claims.get("exp") or (self.now() + 7 * DAY)))

    def _need(self, token: Optional[str], role: Optional[str] = None) -> dict:
        s = self.session(token)
        if not s:
            raise PermissionError("Please sign in first.")
        if role and s["role"] != role:
            raise PermissionError("Staff access only." if role == "staff" else "Students and employees only.")
        return s

    # ------------------------------------------------------------------ editable accounts (staff)
    def list_accounts(self, token: Optional[str]) -> List[dict]:
        with self._lock:
            self._need(token, "staff")
            return self.accounts.all_accounts()

    def upsert_account(
        self,
        token: Optional[str],
        data: dict,
        create_only: bool = False,
        update_only: bool = False,
    ) -> dict:
        with self._lock:
            actor = self._need(token, "staff")
            acc = self.accounts.upsert(data, actor_username=actor["username"], create_only=create_only, update_only=update_only)
            op = "ACCOUNT_CREATED" if create_only else "ACCOUNT_UPDATED"
            self._record("accounts", op, "Accounts HashTable", f"Saved {acc['role']} account")
            return acc

    def delete_account(self, token: Optional[str], username: str) -> bool:
        with self._lock:
            actor = self._need(token, "staff")
            ok = self.accounts.delete(username, actor_username=actor["username"])
            self._record("accounts", "ACCOUNT_DELETED", "Accounts HashTable", "Removed user account")
            return ok

    # ------------------------------------------------------------------ indexing helpers
    def _searchable(self, it: dict) -> bool:
        return it["status"] in (STATUS["UNCLAIMED"], STATUS["CLAIM_PENDING"])

    def _item_tokens(self, it: dict) -> List[str]:
        cat = self.categories.get(it["category"])
        cat_label = cat["label"] if cat else ""
        return list(dict.fromkeys(clean_tokens(" ".join([it["title"], " ".join(it.get("tags") or []), cat_label, it.get("description", "")]))))

    def _index_item(self, it: dict) -> None:
        words = with_synonyms(self._item_tokens(it))
        it["_idx"] = words
        for w in words:
            self.trie.insert(w, it["id"])
            self.vocab.set(w, (self.vocab.get(w) or 0) + 1)
        self.categories.get(it["category"])["count"] += 1

    def _unindex_item(self, it: dict) -> None:
        for w in it.get("_idx") or []:
            self.trie.remove(w, it["id"])
            c = (self.vocab.get(w) or 1) - 1
            if c <= 0:
                self.vocab.delete(w)
            else:
                self.vocab.set(w, c)
        it["_idx"] = []
        self.categories.get(it["category"])["count"] -= 1

    def _reindex_item(self, it: dict, was_searchable: bool) -> None:
        now_searchable = self._searchable(it)
        if was_searchable and not now_searchable:
            self._unindex_item(it)
            self._rebuild_by_id()
        elif not was_searchable and now_searchable:
            self._index_item(it)
            self._rebuild_by_id()

    def _rebuild_by_id(self) -> None:
        searchable = [it for it in self.items.values() if self._searchable(it)]
        self.by_id = merge_sort(searchable, key=lambda x: _num_id(x["id"]))

    def _group_key(self, it: dict) -> str:
        return f"{it['category']}|{normalize(it['title'])}"

    def _group_add(self, it: dict) -> None:
        k = self._group_key(it)
        arr = self.title_groups.get(k) or []
        if it["id"] not in arr:
            arr.append(it["id"])
        self.title_groups.set(k, arr)

    def _ingest_item(self, it: dict) -> None:
        self.items.set(it["id"], it)
        self._group_add(it)
        pos = lower_bound(self.by_time, it["foundAt"] + 1, key=lambda x: x["foundAt"]).index
        self.by_time.insert(pos, it)
        if it["status"] == STATUS["PENDING"] and it.get("code"):
            self.codes.set(it["code"], it["id"])
        if self._searchable(it):
            self._index_item(it)

    def _report_words(self, r: dict) -> List[str]:
        cat = self.categories.get(r["category"])
        cat_label = cat["label"] if cat else ""
        return with_synonyms(clean_tokens(" ".join([r["title"], " ".join(r.get("tags") or []), cat_label, r.get("description", "")])))

    def _index_report(self, r: dict) -> None:
        for w in self._report_words(r):
            self.report_trie.insert(w, r["id"])
            self.report_vocab.set(w, (self.report_vocab.get(w) or 0) + 1)

    def _unindex_report(self, r: dict) -> None:
        for w in self._report_words(r):
            self.report_trie.remove(w, r["id"])
            c = (self.report_vocab.get(w) or 1) - 1
            if c <= 0:
                self.report_vocab.delete(w)
            else:
                self.report_vocab.set(w, c)

    # ------------------------------------------------------------------ audit & history (LinkedList + Stack)
    def _log(self, actor: dict, action: str, item_id: Optional[str], detail: str) -> dict:
        self.seq["audit"] += 1
        entry = {
            "seq": self.seq["audit"],
            "at": self.now(),
            "actor": actor["name"],
            "role": actor["role"],
            "action": action,
            "itemId": item_id,
            "detail": detail or "",
        }
        self.audit_trail.append(entry)
        return entry

    def _hist(self, item_id: str) -> Stack:
        st = self.history.get(item_id)
        if st is None:
            st = Stack(limit=64)
            self.history.set(item_id, st)
        return st

    def _transition(self, item: dict, to_status: str, actor: dict, kind: str, **extra: Any) -> None:
        frm = item["status"]
        if to_status not in ALLOWED[frm]:
            raise ValueError(f"Cannot move an item from {LABEL[frm]} to {LABEL[to_status]}.")
        was_searchable = self._searchable(item)
        item["status"] = to_status
        self._hist(item["id"]).push({"type": kind, "from": frm, "to": to_status, "at": self.now(), "actor": actor["name"], **extra})
        self.undo_stack.push(item["id"])
        self._reindex_item(item, was_searchable)

    # ------------------------------------------------------------------ views
    def public_item(self, it: dict) -> dict:
        grp = self.title_groups.get(self._group_key(it)) or []
        twins = sum(1 for gid in grp if gid != it["id"] and self._searchable(self.items.get(gid)))
        return {
            "id": it["id"],
            "numId": _num_id(it["id"]),
            "title": it["title"],
            "category": it["category"],
            "categoryLabel": self.categories.get(it["category"])["label"],
            "tags": list(it.get("tags") or []),
            "description": it.get("description", ""),
            "gate": it["gate"],
            "gateName": self.gates.get(it["gate"])["name"],
            "foundAt": it["foundAt"],
            "status": it["status"],
            "statusLabel": LABEL[it["status"]],
            "photo": it.get("photo"),
            "lookalikes": twins,
        }

    def staff_item(self, it: dict) -> dict:
        age_days = (self.now() - it["foundAt"]) / DAY
        return {
            **self.public_item(it),
            "secret": it.get("secret", ""),
            "finderName": it.get("finderName", ""),
            "finderId": it.get("finderId", ""),
            "code": it.get("code"),
            "flaggedAt": it.get("flaggedAt"),
            "disposition": it.get("disposition"),
            "source": it.get("source", "staff"),
            "ageDays": age_days,
            "createdAt": it.get("createdAt", it["foundAt"]),
        }

    def public_report(self, r: dict) -> dict:
        cat = self.categories.get(r["category"])
        gate = self.gates.get(r["gate"])
        return {
            "id": r["id"],
            "title": r["title"],
            "category": r["category"],
            "categoryLabel": cat["label"] if cat else r["category"],
            "tags": list(r.get("tags") or []),
            "description": r.get("description", ""),
            "gate": r["gate"],
            "gateName": gate["name"] if gate else r["gate"],
            "lostAt": r["lostAt"],
            "status": r["status"],
            "createdAt": r["createdAt"],
        }

    def _resolve_item(self, item_id: Any) -> Optional[dict]:
        raw = str(item_id or "").strip().upper()
        it = self.items.get(raw)
        if it is not None:
            return it
        n = _num_id(raw)
        return self.items.get(_fmt_item_id(n)) if n > 0 else None

    def get_item(self, item_id: Any, staff: bool = False) -> Optional[dict]:
        with self._lock:
            it = self._resolve_item(item_id)
            if not it:
                return None
            return self.staff_item(it) if staff else self.public_item(it)

    def find_by_id(self, item_id: Any, algorithm: str = "binary", trace: bool = False, staff: bool = False) -> dict:
        """Look up a searchable item in by_id using linear, jump, or binary search."""
        with self._lock:
            raw = str(item_id or "").strip().upper()
            m = re.fullmatch(r"(?:I-)?(\d+)", raw)
            if not m:
                raise ValueError("item id must be a whole number or I-0001 format")
            num = int(m.group(1))
            if num <= 0:
                raise ValueError("item id must be positive")
            res = searching.run(algorithm, self.by_id, num, key=lambda it: _num_id(it["id"]), trace=trace)
            out = res.to_dict()
            out["item"] = None
            if res.found:
                it = self.by_id[res.index]
                out["item"] = self.staff_item(it) if staff else self.public_item(it)
            elif staff:
                # Staff may also inspect non-searchable items (pending/claimed/archived) via HashTable
                it = self.items.get(_fmt_item_id(num))
                if it:
                    out["found"] = True
                    out["item"] = self.staff_item(it)
            return out

    def lookalikes(self, item_id: Any) -> List[dict]:
        with self._lock:
            it = self._resolve_item(item_id)
            if not it:
                return []
            grp = [self.items.get(i) for i in (self.title_groups.get(self._group_key(it)) or [])]
            active = [x for x in grp if x and self._searchable(x)]
            return [self.public_item(x) for x in merge_sort(active, key=lambda x: x["foundAt"])]

    def bootstrap(self, token: Optional[str] = None) -> dict:
        with self._lock:
            s = self.session(token)
            user = None if not s else {k: v for k, v in s.items() if k != "submissions" and not k.startswith("_")}
            badges: Dict[str, int] = {}
            if s and s["role"] == "staff":
                badges["desk"] = len(self.pending_queue()) + len(self.claim_queue())
                badges["cleanup"] = self.due_count()
            elif s:
                badges["activity"] = self.unseen_alerts(token)
            cats = [self.categories.get(cid) for cid, _ in CATEGORIES]
            return {
                "now": self.now(),
                "user": user,
                "badges": badges,
                "categories": cats,
                "gates": [[gid, gname] for gid, gname in GATES],
                "labels": LABEL,
                "stats": self.stats(),
                "accountsFile": os.path.basename(self.accounts.path),
            }

    # ------------------------------------------------------------------ search & autocomplete
    def suggest(self, text: str, limit: int = 6, silent: bool = False) -> List[str]:
        with self._lock:
            toks = tokenize(text)
            if not toks:
                return []
            last = toks.pop()
            head = " ".join(toks)
            out = [f"{head} {w}" if head else w for w in self.trie.suggest(last, limit)]
            if not silent and out:
                self._record("search", "SUGGEST", "Trie prefix walk", f'Autocomplete "{last}" -> {len(out)} completion(s)', {"prefix": last, "count": len(out)})
            return out

    def search(
        self,
        q: str = "",
        category: str = "",
        gate: str = "",
        low: Optional[float] = None,
        high: Optional[float] = None,
        sort: str = "relevance",
        algorithm: str = "binary",
        silent: bool = False,
    ) -> dict:
        with self._lock:
            if sort not in ("relevance", "newest", "oldest"):
                raise ValueError("sort must be relevance, newest, or oldest")
            if algorithm not in ("binary", "linear"):
                raise ValueError("algorithm must be binary or linear")
            if low is not None and high is not None and low > high:
                raise ValueError("start of time window is after its end")

            started = time.perf_counter()
            toks = clean_tokens(q)
            did_you_mean: Optional[str] = None
            scores: Dict[str, int] = {}

            if not toks:
                scores = {it["id"]: 0 for it in self.by_time if self._searchable(it)}
            else:
                fixed, corrected = [], False
                vocab_words = self.vocab.keys()
                for t in toks:
                    if self.trie.has_prefix(t):
                        fixed.append(t)
                        continue
                    best, best_sim = None, 0.0
                    for w in vocab_words:
                        sim = word_similarity(t, w)
                        if sim > best_sim:
                            best, best_sim = w, sim
                    if best and best_sim >= FIX_THRESHOLD:
                        fixed.append(best)
                        corrected = True
                    else:
                        fixed.append(t)
                if corrected:
                    did_you_mean = " ".join(fixed)
                sets = [self.trie.search_prefix(t) for t in fixed]
                order = sorted(range(len(sets)), key=lambda i: len(sets[i]))
                inter = set(sets[order[0]])
                for i in order[1:]:
                    inter &= sets[i]
                pool = inter if inter else set().union(*sets)
                for item_id in pool:
                    it = self.items.get(item_id)
                    if not it or not self._searchable(it):
                        continue
                    title_toks = clean_tokens(it["title"])
                    scores[item_id] = sum(
                        (3 if any(w.startswith(fixed[i]) for w in title_toks) else 1)
                        for i in range(len(fixed)) if item_id in sets[i]
                    )

            window_comparisons = 0
            if low is not None or high is not None:
                lo = float("-inf") if low is None else low
                hi = float("inf") if high is None else high
                fn = range_search_binary if algorithm == "binary" else range_search_linear
                in_win, window_comparisons = fn(self.by_time, lo, hi, key=lambda x: x["foundAt"])
                keep = {it["id"] for it in in_win}
                scores = {iid: sc for iid, sc in scores.items() if iid in keep}

            rows = [
                self.items.get(iid) for iid in scores
                if (not category or self.items.get(iid)["category"] == category)
                and (not gate or self.items.get(iid)["gate"] == gate)
            ]
            if sort == "oldest":
                rows = merge_sort(rows, key=lambda x: x["foundAt"])
            elif sort == "newest":
                rows = merge_sort(rows, key=lambda x: x["foundAt"], reverse=True)
            else:
                rows = merge_sort(rows, key=lambda x: (scores[x["id"]], x["foundAt"]), reverse=True)

            ms = round((time.perf_counter() - started) * 1000, 3)
            if rows and q.strip():
                self.last_focus_item_id = rows[0]["id"]
            if not silent:
                if did_you_mean:
                    self._record("search", "TYPO_FIX", "Levenshtein DP", f'Corrected "{q.strip()}" -> "{did_you_mean}"', {"query": q.strip(), "fixed": did_you_mean})
                lbl = f'"{q.strip()}"' if q.strip() else ("filtered inventory" if (category or gate or low is not None) else "all held items")
                dsa_name = f"Trie + {algorithm} window + MergeSort" if toks else f"{algorithm} scan + MergeSort"
                self._record("search", "SEARCH", dsa_name, f"Searched {lbl} -> {len(rows)} item(s)", {"matches": len(rows), "windowComparisons": window_comparisons, "algorithm": algorithm, "ms": ms})

            return {
                "results": [{"item": self.public_item(r), "score": scores[r["id"]]} for r in rows],
                "ids": [r["id"] for r in rows],
                "total": len(rows),
                "did_you_mean": did_you_mean,
                "didYouMean": did_you_mean,
                "metrics": {
                    "engine": "python",
                    "algorithm": algorithm,
                    "indexed": len(self.by_id),
                    "window_comparisons": window_comparisons,
                    "windowComparisons": window_comparisons,
                    "trieWords": self.trie.word_count,
                    "ms": ms,
                },
            }

    def search_missing(
        self,
        q: str = "",
        category: str = "",
        gate: str = "",
        low: Optional[float] = None,
        high: Optional[float] = None,
        sort: str = "relevance",
        silent: bool = True,
    ) -> dict:
        with self._lock:
            open_map = {r["id"]: r for r in self.reports if r["status"] == "OPEN"}
            toks = clean_tokens(q)
            did_you_mean: Optional[str] = None
            scores: Dict[str, int] = {}

            if not toks:
                scores = {rid: 0 for rid in open_map}
            else:
                fixed, corrected = [], False
                vocab_words = self.report_vocab.keys()
                for t in toks:
                    if self.report_trie.has_prefix(t):
                        fixed.append(t)
                        continue
                    best, best_sim = None, 0.0
                    for w in vocab_words:
                        sim = word_similarity(t, w)
                        if sim > best_sim:
                            best, best_sim = w, sim
                    if best and best_sim >= FIX_THRESHOLD:
                        fixed.append(best)
                        corrected = True
                    else:
                        fixed.append(t)
                if corrected:
                    did_you_mean = " ".join(fixed)
                sets = [self.report_trie.search_prefix(t) for t in fixed]
                order = sorted(range(len(sets)), key=lambda i: len(sets[i]))
                inter = set(sets[order[0]])
                for i in order[1:]:
                    inter &= sets[i]
                pool = inter if inter else set().union(*sets)
                for rid in pool:
                    r = open_map.get(rid)
                    if not r:
                        continue
                    title_toks = clean_tokens(r["title"])
                    scores[rid] = sum(
                        (3 if any(w.startswith(fixed[i]) for w in title_toks) else 1)
                        for i in range(len(fixed)) if rid in sets[i]
                    )

            lo = float("-inf") if low is None else low
            hi = float("inf") if high is None else high
            rows = [
                open_map[rid] for rid in scores
                if rid in open_map
                and lo <= open_map[rid]["lostAt"] <= hi
                and (not category or open_map[rid]["category"] == category)
                and (not gate or open_map[rid]["gate"] == gate)
            ]
            if sort == "oldest":
                rows = merge_sort(rows, key=lambda x: x["lostAt"])
            elif sort == "newest":
                rows = merge_sort(rows, key=lambda x: x["lostAt"], reverse=True)
            else:
                rows = merge_sort(rows, key=lambda x: (scores[x["id"]], x["lostAt"]), reverse=True)

            if not silent and (q.strip() or category or gate or low is not None):
                self._record("search", "SEARCH_MISSING", "Report Trie + MergeSort", f"Searched missing posts -> {len(rows)} open notice(s)", {"matches": len(rows)})
            return {
                "results": [{"report": self.public_report(r), "score": scores[r["id"]]} for r in rows],
                "total": len(rows),
                "did_you_mean": did_you_mean,
                "didYouMean": did_you_mean,
            }

    # ------------------------------------------------------------------ intake
    def _validate_item_fields(self, data: dict, staff: bool) -> dict:
        title = str(data.get("title") or "").strip()
        if len(title) < 3 or len(title) > 60:
            raise ValueError("Give the item a short title (3-60 characters).")
        description = str(data.get("description") or "").strip()[:300]
        if _looks_spammy(title) or _looks_spammy(description):
            raise ValueError("That entry looks like spam. Please describe the item plainly.")
        category = str(data.get("category") or "")
        gate = str(data.get("gate") or "")
        if not self.categories.has(category):
            raise ValueError("Choose a category.")
        if not self.gates.has(gate):
            raise ValueError("Choose a gate or location.")
        raw_tags = data.get("tags") or ""
        if isinstance(raw_tags, list):
            raw_tags = ",".join(str(x) for x in raw_tags)
        tags = list(dict.fromkeys(normalize(x) for x in re.split(r"[,;\n]", str(raw_tags)) if normalize(x)))[:8]
        found_at = _finite_int(data.get("foundAt"), self.now(), "foundAt")
        if found_at > self.now() + 5 * MIN:
            raise ValueError("The time found can't be in the future.")
        if not staff and found_at < self.now() - 7 * DAY:
            raise ValueError("Self-service reports must be within the last 7 days. Bring older items to the security office.")
        return {"title": title, "description": description, "category": category, "gate": gate, "tags": tags, "foundAt": found_at}

    def _new_code(self) -> str:
        while True:
            c = "".join(CODE_ALPHABET[self.rng.randrange(len(CODE_ALPHABET))] for _ in range(5))
            if not self.codes.has(c):
                return c

    def create_found_item(self, token: Optional[str], data: dict) -> dict:
        with self._lock:
            s = self._need(token)
            staff = s["role"] == "staff"
            if not staff:
                if (self.strikes.get(s["studentId"]) or 0) >= 2:
                    raise ValueError("Self-service reports are paused on your account. Please hand items directly to campus security.")
                if data.get("website"):
                    raise ValueError("Submission blocked.")
                s["submissions"] = [t for t in s["submissions"] if t > self.now() - 10 * MIN]
                if len(s["submissions"]) >= 3:
                    raise ValueError("Too many reports in a short time. Try again in a few minutes.")
            f = self._validate_item_fields(data, staff)
            dup_key = f"{self._group_key(f)}|{f['gate']}"
            for ex in self.items.values():
                if f"{self._group_key(ex)}|{ex['gate']}" == dup_key and ex["createdAt"] > self.now() - 10 * MIN and ex["finderId"] == s["studentId"]:
                    raise ValueError("You already reported this item a moment ago.")
            photo = _validate_photo(data.get("photo"))
            self.seq["item"] += 1
            it = {
                "id": _fmt_item_id(self.seq["item"]),
                **f,
                "photo": photo,
                "secret": str(data.get("secret") or "").strip()[:300],
                "status": STATUS["UNCLAIMED"] if staff else STATUS["PENDING"],
                "finderName": s["name"],
                "finderId": s["studentId"],
                "source": "staff" if staff else "self-service",
                "createdAt": self.now(),
                "code": None,
            }
            if not staff:
                it["code"] = self._new_code()
                self.codes.set(it["code"], it["id"])
                s["submissions"].append(self.now())
            self._ingest_item(it)
            if self._searchable(it):
                self._rebuild_by_id()
            self._hist(it["id"]).push({"type": "create", "from": None, "to": it["status"], "at": self.now(), "actor": s["name"]})
            self._log(s, "ITEM_LOGGED", it["id"], f"{it['title']} @ {self.gates.get(it['gate'])['name']} ({'staff intake' if staff else 'self-service, awaiting drop-off'})")
            alerts = self._match_item_against_reports(it) if self._searchable(it) else []
            self.last_focus_item_id = it["id"]
            self._record(
                "intake" if staff else "found",
                "ITEM_LOGGED",
                "HashTable + Trie + Smart match" if staff else "HashTable + Drop-off Queue",
                f"{it['id']} \"{it['title']}\" logged ({'Unclaimed' if staff else 'Pending drop-off queued'})",
                {"itemId": it["id"], "alerts": len(alerts), "longestChain": self.items.longest_chain()},
            )
            self._save_disk()
            return {"item": self.staff_item(it), "alerts": len(alerts)}

    # ------------------------------------------------------------------ front desk drop-offs (FIFO Queue)
    def pending_queue(self, gate: str = "") -> List[dict]:
        with self._lock:
            rows = [it for it in self.items.values() if it["status"] == STATUS["PENDING"] and (not gate or it["gate"] == gate)]
            ordered = merge_sort(rows, key=lambda x: x["createdAt"])
            q = Queue()
            for it in ordered:
                q.enqueue({**self.staff_item(it), "stale": self.now() - it["createdAt"] > 48 * HOUR})
            return q.to_list()

    def receive_item(self, token: Optional[str], id_or_code: str, secret: Optional[str] = None) -> dict:
        with self._lock:
            s = self._need(token, "staff")
            key = str(id_or_code or "").strip().upper()
            item_id = self.codes.get(key) or (key if self.items.has(key) else None)
            it = self.items.get(item_id) if item_id else None
            if not it:
                raise ValueError("No pending item matches that drop-off code.")
            if it["status"] != STATUS["PENDING"]:
                raise ValueError(f"{it['id']} is already {LABEL[it['status']]}.")
            if secret is not None and str(secret).strip():
                it["secret"] = str(secret).strip()[:300]
            self._transition(it, STATUS["UNCLAIMED"], s, "receive")
            if it.get("code"):
                self.codes.delete(it["code"])
            self._log(s, "ITEM_VERIFIED", it["id"], f"Physically received at {self.gates.get(it['gate'])['name']}")
            alerts = self._match_item_against_reports(it)
            top_hist = self._hist(it["id"]).peek()
            if top_hist is not None and alerts:
                top_hist["alertIds"] = [a["id"] for a in alerts]
            self.last_focus_item_id = it["id"]
            self._record("desk", "ITEM_VERIFIED", "Drop-off Queue + Trie index + Smart match", f"Confirmed drop-off {it['id']} \"{it['title']}\"", {"itemId": it["id"], "alerts": len(alerts)})
            self._save_disk()
            return {"item": self.staff_item(it), "alerts": len(alerts)}

    def reject_pending(self, token: Optional[str], item_id: str, reason: str = "") -> dict:
        with self._lock:
            s = self._need(token, "staff")
            it = self._resolve_item(item_id)
            if not it or it["status"] != STATUS["PENDING"]:
                raise ValueError("Only pending items can be rejected.")
            why = reason or "spam / never dropped off"
            self._transition(it, STATUS["ARCHIVED"], s, "rejectPending", reason=why)
            if it.get("code"):
                self.codes.delete(it["code"])
            self.strikes.set(it["finderId"], (self.strikes.get(it["finderId"]) or 0) + 1)
            self._log(s, "PENDING_REJECTED", it["id"], f"Rejected ({why}); strike on {it['finderId']}")
            self._record("desk", "PENDING_REJECTED", "Drop-off Queue + Strike HashTable + Undo Stack", f"Rejected pending {it['id']} \"{it['title']}\"", {"itemId": it["id"]})
            self._save_disk()
            return self.staff_item(it)

    # ------------------------------------------------------------------ claims (Levenshtein DP + FIFO Queue)
    def submit_claim(self, token: Optional[str], item_id: str, details: str, contact: str = "") -> dict:
        with self._lock:
            s = self._need(token, "student")
            it = self._resolve_item(item_id)
            if not it:
                raise ValueError("Item not found.")
            if it["status"] != STATUS["UNCLAIMED"]:
                msg = "Someone has already started a claim on this item. Visit the security office if it's yours." if it["status"] == STATUS["CLAIM_PENDING"] else "This item can't be claimed right now."
                raise ValueError(msg)
            if it["finderId"] == s["studentId"]:
                raise ValueError("You reported this item, so you can't claim it. Ask security if you need help.")
            det = str(details or "").strip()
            if len(det) < 8:
                raise ValueError("Describe at least one detail that only the owner would know.")
            ak = f"{s['studentId']}|{it['id']}"
            if (self.attempts.get(ak) or 0) >= 3:
                raise ValueError("Too many unsuccessful attempts. Please visit the security office with a valid ID.")
            secret_text = str(it.get("secret") or "").strip()
            manual = not bool(secret_text)
            m = {"score": None, "matched": [], "missed": []} if manual else claim_match(secret_text, det)
            if not manual and not m["matched"] and not m["missed"]:
                manual = True
                m = {"score": None, "matched": [], "missed": []}
            self.last_focus_item_id = it["id"]
            if not manual and m["score"] < CLAIM_PASS:
                fails = (self.attempts.get(ak) or 0) + 1
                self.attempts.set(ak, fails)
                self._log(s, "CLAIM_FAILED", it["id"], f"Details did not match (attempt {fails} of 3)")
                self._record("search", "CLAIM_CHECK", "Levenshtein DP claim_match", f"Claim verification failed on {it['id']} ({round(m['score'] * 100)}% < 50%)", {"itemId": it["id"], "accepted": False})
                self._save_disk()
                return {
                    "ok": False,
                    "attemptsLeft": 3 - fails,
                    "message": "Those details don't match what security has on file. Think about marks, stickers, contents or the lock screen, and try again.",
                }
            self.seq["claim"] += 1
            claim = {
                "id": f"C-{self.seq['claim']:04d}",
                "itemId": it["id"],
                "claimantId": s["studentId"],
                "claimantName": s["name"],
                "contact": str(contact or "").strip()[:80],
                "details": det[:300],
                "score": m["score"],
                "matched": m["matched"],
                "missed": m["missed"],
                "manual": manual,
                "at": self.now(),
                "status": "PENDING",
            }
            self.claims.append(claim)
            self._transition(it, STATUS["CLAIM_PENDING"], s, "claim", claimId=claim["id"])
            self._log(s, "CLAIM_SUBMITTED", it["id"], "No private detail on file: manual check needed" if manual else f"Detail match {round(m['score'] * 100)}%")
            self._record("search", "CLAIM_CHECK", "Levenshtein DP + Claim FIFO Queue", f"Claim {claim['id']} queued on {it['id']}", {"itemId": it["id"], "claimId": claim["id"], "accepted": True})
            self._save_disk()
            # Never return matched/missed/score to student caller
            safe_claim = {k: v for k, v in claim.items() if k not in ("matched", "missed", "score")}
            return {"ok": True, "claim": safe_claim, "item": self.public_item(it)}

    def claim_queue(self) -> List[dict]:
        with self._lock:
            q = Queue()
            for c in self.claims:
                if c["status"] == "PENDING" and self.items.has(c["itemId"]):
                    q.enqueue({"claim": dict(c), "item": self.staff_item(self.items.get(c["itemId"]))})
            return q.to_list()

    def approve_claim(self, token: Optional[str], claim_id: str) -> dict:
        with self._lock:
            s = self._need(token, "staff")
            c = next((x for x in self.claims if x["id"] == claim_id and x["status"] == "PENDING"), None)
            if not c:
                raise ValueError("Claim not found or already decided.")
            it = self.items.get(c["itemId"])
            c["status"] = "APPROVED"
            c["decidedAt"] = self.now()
            it["claimedBy"] = c["claimantId"]
            it["claimedAt"] = self.now()
            self._transition(it, STATUS["CLAIMED"], s, "approve", claimId=claim_id)
            self._log(s, "CLAIM_APPROVED", it["id"], f"Released to {c['claimantName']} ({c['claimantId']}) after ID check")
            self.last_focus_item_id = it["id"]
            self._record("desk", "CLAIM_APPROVED", "Claim Queue dequeue + Trie remove + Stack", f"Approved {claim_id} -> released {it['id']} \"{it['title']}\"", {"itemId": it["id"], "claimId": claim_id})
            self._save_disk()
            return self.staff_item(it)

    def reject_claim(self, token: Optional[str], claim_id: str, reason: str = "") -> dict:
        with self._lock:
            s = self._need(token, "staff")
            c = next((x for x in self.claims if x["id"] == claim_id and x["status"] == "PENDING"), None)
            if not c:
                raise ValueError("Claim not found or already decided.")
            it = self.items.get(c["itemId"])
            c["status"] = "REJECTED"
            c["decidedAt"] = self.now()
            self._transition(it, STATUS["UNCLAIMED"], s, "rejectClaim", claimId=claim_id)
            self._log(s, "CLAIM_REJECTED", it["id"], f"Claim by {c['claimantName']} rejected{(': ' + reason) if reason else ''}")
            self._record("desk", "CLAIM_REJECTED", "Claim Queue dequeue + Stack", f"Rejected {claim_id} -> {it['id']} back to Unclaimed", {"itemId": it["id"], "claimId": claim_id})
            self._save_disk()
            return self.staff_item(it)

    # ------------------------------------------------------------------ retention (MinHeap oldest first)
    def set_retention(self, token: Optional[str], days: Any) -> int:
        with self._lock:
            s = self._need(token, "staff")
            d = max(30, min(60, _finite_int(days, 30, "days")))
            self.settings["retentionDays"] = d
            self._log(s, "RETENTION_SET", None, f"Retention limit set to {d} days")
            self.sweep_retention()
            self._save_disk()
            return d

    def _retention_heap(self) -> MinHeap:
        h = MinHeap(key=lambda it: (it["foundAt"], it["id"]))
        for it in self.items.values():
            if it["status"] == STATUS["UNCLAIMED"]:
                h.push(it)
        return h

    def retention_queue(self, limit: int = 60) -> List[dict]:
        with self._lock:
            lim = self.settings["retentionDays"]
            out = []
            for it in self._retention_heap().smallest(limit):
                age_days = (self.now() - it["foundAt"]) / DAY
                out.append({
                    "item": self.staff_item(it),
                    "ageDays": age_days,
                    "due": age_days >= lim,
                    "daysOver": max(0.0, age_days - lim),
                })
            return out

    def sweep_retention(self) -> int:
        with self._lock:
            lim = self.settings["retentionDays"]
            sys_actor = {"name": "System", "role": "system"}
            flagged = 0
            changed = False
            for it in self.items.values():
                if it["status"] != STATUS["UNCLAIMED"]:
                    continue
                due = (self.now() - it["foundAt"]) / DAY >= lim
                if due and not it.get("flaggedAt"):
                    it["flaggedAt"] = self.now()
                    flagged += 1
                    changed = True
                    self._log(sys_actor, "RETENTION_FLAG", it["id"], f"Past {lim}-day retention limit")
                elif not due and it.get("flaggedAt"):
                    it["flaggedAt"] = None
                    changed = True
            if changed:
                self._save_disk()
            if flagged > 0:
                self._record("cleanup", "RETENTION_SWEEP", "MinHeap priority scan", f"Flagged {flagged} overdue item(s) past {lim}-day limit", {"flagged": flagged, "retentionDays": lim})
            return flagged

    def due_count(self) -> int:
        return sum(1 for r in self.retention_queue(10_000) if r["due"])

    def archive_item(self, token: Optional[str], item_id: str, disposition: str = "archived") -> dict:
        with self._lock:
            s = self._need(token, "staff")
            it = self._resolve_item(item_id)
            if not it:
                raise ValueError("Item not found.")
            d = "donated" if disposition == "donated" else "archived"
            it["disposition"] = d
            was_pending = it["status"] == STATUS["PENDING"]
            self._transition(it, STATUS["ARCHIVED"], s, "archive", disposition=d)
            if was_pending and it.get("code"):
                self.codes.delete(it["code"])
            self._log(s, "ITEM_DONATED" if d == "donated" else "ITEM_ARCHIVED", it["id"], f"{d.capitalize()} after retention period")
            self._record("cleanup", "ITEM_ARCHIVED", "MinHeap + Trie remove + Undo Stack", f"{d.capitalize()} {it['id']} \"{it['title']}\"", {"itemId": it["id"], "disposition": d})
            self._save_disk()
            return self.staff_item(it)

    def process_oldest(self, token: Optional[str], disposition: str = "archived") -> dict:
        with self._lock:
            self._need(token, "staff")
            h = self._retention_heap()
            if len(h) == 0:
                raise ValueError("Nothing is past the retention limit.")
            oldest = h.pop()
            if (self.now() - oldest["foundAt"]) / DAY < self.settings["retentionDays"]:
                raise ValueError("Nothing is past the retention limit.")
            return self.archive_item(token, oldest["id"], disposition)

    # ------------------------------------------------------------------ undo & audit (Stack + LinkedList)
    def undo_peek(self) -> Optional[dict]:
        with self._lock:
            if self.undo_stack.is_empty():
                return None
            item_id = self.undo_stack.peek()
            h = self._hist(item_id)
            if h.is_empty():
                return None
            e = h.peek()
            it = self.items.get(item_id)
            return {"itemId": item_id, "title": it["title"] if it else item_id, "type": e["type"], "from": e["from"], "to": e["to"]}

    def undo(self, token: Optional[str]) -> dict:
        with self._lock:
            s = self._need(token, "staff")
            if self.undo_stack.is_empty():
                raise ValueError("Nothing to undo.")
            item_id = self.undo_stack.pop()
            it = self.items.get(item_id)
            e = self._hist(item_id).pop()
            was_searchable = self._searchable(it)
            it["status"] = e["from"]
            if e["type"] == "claim":
                c = next((x for x in self.claims if x["id"] == e.get("claimId")), None)
                if c:
                    c["status"] = "CANCELLED"
            elif e["type"] in ("approve", "rejectClaim"):
                c = next((x for x in self.claims if x["id"] == e.get("claimId")), None)
                if c:
                    c["status"] = "PENDING"
                    c["decidedAt"] = None
                it["claimedBy"] = None
                it["claimedAt"] = None
            elif e["type"] == "archive":
                it["disposition"] = None
                if e["from"] == STATUS["PENDING"] and it.get("code"):
                    self.codes.set(it["code"], it["id"])
            elif e["type"] == "receive":
                if it.get("code"):
                    self.codes.set(it["code"], it["id"])
                drop_ids = set(e.get("alertIds") or [])
                if drop_ids:
                    kept = []
                    for a in self.alerts:
                        if a["id"] in drop_ids:
                            self.alert_keys.delete(f"{a['reportId']}|{a['itemId']}")
                        else:
                            kept.append(a)
                    self.alerts = kept
            elif e["type"] == "rejectPending":
                if it.get("code"):
                    self.codes.set(it["code"], it["id"])
                self.strikes.set(it["finderId"], max(0, (self.strikes.get(it["finderId"]) or 1) - 1))
            self._reindex_item(it, was_searchable)
            self._log(s, "ROLLBACK", it["id"], f"Reverted {LABEL[e['to']]} -> {LABEL[e['from']]} ({e['type']})")
            self.last_focus_item_id = it["id"]
            self._record("desk", "UNDO", "Undo Stack LIFO pop", f"Rolled back {it['id']} \"{it['title']}\" ({LABEL[e['to']]} -> {LABEL[e['from']]})", {"itemId": it["id"], "stackDepth": len(self.undo_stack)})
            self._save_disk()
            return self.staff_item(it)

    def item_history(self, item_id: str) -> List[dict]:
        with self._lock:
            it = self._resolve_item(item_id)
            if not it:
                return []
            st = self.history.get(it["id"])
            return st.to_list() if st else []

    def audit_log(self, item_id: str = "", action: str = "") -> List[dict]:
        with self._lock:
            iid = str(item_id or "").strip().upper()
            act = str(action or "").strip()
            rows = [e for e in self.audit_trail.to_list() if (not iid or e.get("itemId") == iid) and (not act or e.get("action") == act)]
            return list(reversed(rows))

    # ------------------------------------------------------------------ missing reports & smart matching
    def _score_tokens(self, x: dict) -> set:
        return {canon(t) for t in clean_tokens(f"{x['title']} {' '.join(x.get('tags') or [])}") if t not in MATCH_STOPWORDS}

    def match_score(self, it: dict, rep: dict) -> float:
        a, b = self._score_tokens(it), self._score_tokens(rep)
        inter = len(a & b)
        dice = (2 * inter) / (len(a) + len(b)) if (a or b) else 0.0
        cat = 1.0 if it["category"] == rep["category"] else 0.0
        loc = 1.0 if it["gate"] == rep["gate"] else 0.0
        time_ok = 1.0 if rep["lostAt"] <= it["foundAt"] + 2 * HOUR else 0.3
        return min(1.0, (0.65 * dice + 0.25 * cat + 0.10 * loc) * time_ok)

    def _add_alert(self, rep: dict, it: dict, score: float, actor: dict) -> Optional[dict]:
        key = f"{rep['id']}|{it['id']}"
        if self.alert_keys.has(key):
            return None
        self.seq["alert"] += 1
        a = {"id": f"A-{self.seq['alert']:04d}", "reportId": rep["id"], "itemId": it["id"], "score": score, "at": self.now(), "seen": False}
        self.alerts.append(a)
        self.alert_keys.set(key, a["id"])
        self._log(actor, "MATCH_ALERT", it["id"], f"Possible match with report {rep['id']} ({round(score * 100)}%)")
        return a

    def _match_item_against_reports(self, it: dict) -> List[dict]:
        cand = set()
        for w in it.get("_idx") or []:
            cand |= self.report_trie.search_prefix(w)
        out = []
        sys_actor = {"name": "System (smart match)", "role": "system"}
        for rid in cand:
            r = next((x for x in self.reports if x["id"] == rid and x["status"] == "OPEN"), None)
            if not r:
                continue
            sc = self.match_score(it, r)
            if sc >= MATCH_THRESHOLD:
                a = self._add_alert(r, it, sc, sys_actor)
                if a:
                    out.append(a)
        return out

    def create_report(self, token: Optional[str], data: dict) -> dict:
        with self._lock:
            s = self._need(token, "student")
            title = str(data.get("title") or "").strip()
            if len(title) < 3 or len(title) > 60:
                raise ValueError("Give the missing item a short title (3-60 characters).")
            description = str(data.get("description") or "").strip()[:300]
            if _looks_spammy(title) or _looks_spammy(description):
                raise ValueError("That entry looks like spam. Please describe the item plainly.")
            category = str(data.get("category") or "")
            gate = str(data.get("gate") or "")
            if not self.categories.has(category):
                raise ValueError("Choose a category.")
            if not self.gates.has(gate):
                raise ValueError("Choose where you last had it.")
            lost_at = _finite_int(data.get("lostAt"), self.now(), "lostAt")
            if lost_at > self.now() + 5 * MIN:
                raise ValueError("The time lost can't be in the future.")
            raw_tags = data.get("tags") or ""
            if isinstance(raw_tags, list):
                raw_tags = ",".join(str(x) for x in raw_tags)
            tags = list(dict.fromkeys(normalize(x) for x in re.split(r"[,;\n]", str(raw_tags)) if normalize(x)))[:8]
            self.seq["report"] += 1
            rep = {
                "id": f"R-{self.seq['report']:04d}",
                "ownerId": s["studentId"],
                "ownerName": s["name"],
                "contact": str(data.get("contact") or "").strip()[:80],
                "title": title,
                "description": description,
                "category": category,
                "gate": gate,
                "tags": tags,
                "lostAt": lost_at,
                "status": "OPEN",
                "createdAt": self.now(),
            }
            self.reports.append(rep)
            self._index_report(rep)
            self._log(s, "REPORT_FILED", None, f"Missing: {rep['title']} ({rep['id']})")
            matches = []
            for it in self.by_id:
                sc = self.match_score(it, rep)
                if sc >= MATCH_THRESHOLD:
                    self._add_alert(rep, it, sc, s)
                    matches.append({"item": self.public_item(it), "score": sc})
            matches = merge_sort(matches, key=lambda x: x["score"], reverse=True)
            self._record("report", "REPORT_FILED", "Report Trie + Smart matcher", f"Filed missing report {rep['id']} \"{rep['title']}\" ({len(matches)} match(es))", {"reportId": rep["id"], "matches": len(matches)})
            self._save_disk()
            return {"report": rep, "matches": matches}

    def close_report(self, token: Optional[str], report_id: str) -> None:
        with self._lock:
            s = self._need(token, "student")
            r = next((x for x in self.reports if x["id"] == report_id and x["ownerId"] == s["studentId"]), None)
            if not r:
                raise ValueError("Report not found.")
            if r["status"] != "OPEN":
                return
            r["status"] = "CLOSED"
            self._unindex_report(r)
            for a in self.alerts:
                if a["reportId"] == r["id"]:
                    a["seen"] = True
            self._log(s, "REPORT_CLOSED", None, r["id"])
            self._record("activity", "REPORT_CLOSED", "Report Trie prune", f"Closed missing report {r['id']} \"{r['title']}\"", {"reportId": r["id"]})
            self._save_disk()

    def unseen_alerts(self, token: Optional[str]) -> int:
        with self._lock:
            s = self.session(token)
            if not s:
                return 0
            mine = {r["id"] for r in self.reports if r["ownerId"] == s["studentId"] and r["status"] == "OPEN"}
            return sum(1 for a in self.alerts if a["reportId"] in mine and not a["seen"])

    def my_activity(self, token: Optional[str], mark_seen: bool = True) -> dict:
        with self._lock:
            s = self._need(token, "student")
            my_reps = [r for r in reversed(self.reports) if r["ownerId"] == s["studentId"]]
            mine_ids = {r["id"] for r in my_reps}
            if mark_seen:
                changed = False
                for a in self.alerts:
                    if a["reportId"] in mine_ids and not a["seen"]:
                        a["seen"] = True
                        changed = True
                if changed:
                    self._save_disk()
            reports_out = []
            for r in my_reps:
                al = merge_sort([a for a in self.alerts if a["reportId"] == r["id"]], key=lambda x: x["score"], reverse=True)
                reports_out.append({
                    "report": {**r, "gateName": self.gates.get(r["gate"])["name"]},
                    "alerts": [{"alert": a, "item": self.public_item(self.items.get(a["itemId"]))} for a in al if self.items.has(a["itemId"])],
                })
            claims_out = [
                {"claim": {k: v for k, v in c.items() if k not in ("matched", "missed", "score")}, "item": self.public_item(self.items.get(c["itemId"]))}
                for c in reversed(self.claims) if c["claimantId"] == s["studentId"] and self.items.has(c["itemId"])
            ]
            finds_out = [
                {**self.public_item(it), "code": it.get("code")}
                for it in merge_sort([it for it in self.items.values() if it["finderId"] == s["studentId"] and it["source"] == "self-service"], key=lambda x: x["createdAt"], reverse=True)
            ]
            return {"reports": reports_out, "claims": claims_out, "finds": finds_out}

    # ------------------------------------------------------------------ stats & System Pulse
    def stats(self) -> dict:
        with self._lock:
            by = {k: 0 for k in LABEL}
            for it in self.items.values():
                by[it["status"]] += 1
            return {
                "byStatus": by,
                "due": self.due_count(),
                "openClaims": sum(1 for c in self.claims if c["status"] == "PENDING"),
                "openReports": sum(1 for r in self.reports if r["status"] == "OPEN"),
                "alerts": len(self.alerts),
                "total": len(self.items),
                "hash": {"size": len(self.items), "longestChain": self.items.longest_chain(), "buckets": self.items.buckets_count, "collisions": self.items.collisions},
                "trieWords": self.trie.word_count,
            }

    def trace_inventory(
        self,
        target_id: Any = None,
        miss: bool = False,
        low: Optional[float] = None,
        high: Optional[float] = None,
    ) -> dict:
        with self._lock:
            items = [self.public_item(it) for it in self.by_id]
            target_num = 1
            if items:
                if miss:
                    target_num = items[-1]["numId"] + 1
                elif target_id is not None and _num_id(target_id) > 0:
                    target_num = _num_id(target_id)
                elif self.last_focus_item_id and any(x["id"] == self.last_focus_item_id for x in items):
                    target_num = _num_id(self.last_focus_item_id)
                else:
                    target_num = items[len(items) // 2]["numId"]
            key = lambda x: x["numId"]
            results = {name: searching.run(name, items, target_num, key=key, trace=True).to_dict() for name in ("linear", "jump", "binary")}
            by_found = merge_sort(items, key=lambda x: x["foundAt"])
            lo = (self.now() - 7 * DAY) if low is None else low
            hi = float("inf") if high is None else high
            wb_rows, wb_comps = range_search_binary(by_found, lo, hi, key=lambda x: x["foundAt"])
            _, wl_comps = range_search_linear(by_found, lo, hi, key=lambda x: x["foundAt"])
            bin_res = results["binary"]
            return {
                "items": items,
                "targetNum": target_num,
                "targetId": _fmt_item_id(target_num),
                "targetItem": items[bin_res["index"]] if bin_res["found"] else None,
                "miss": bool(miss),
                "results": results,
                "window": {
                    "low": lo,
                    "high": None if hi == float("inf") else hi,
                    "binaryComparisons": wb_comps,
                    "linearComparisons": wl_comps,
                    "matchedCount": len(wb_rows),
                },
            }

    def pulse_snapshot(self) -> dict:
        with self._lock:
            pend = [
                {"id": p["id"], "title": p["title"], "gateName": p["gateName"], "createdAt": p["createdAt"], "stale": p["stale"]}
                for p in self.pending_queue()[:8]
            ]
            claims = [
                {"claimId": c["claim"]["id"], "itemId": c["item"]["id"], "title": c["item"]["title"], "at": c["claim"]["at"]}
                for c in self.claim_queue()[:8]
            ]
            undo_rows = []
            for iid in self.undo_stack.to_list()[:8]:
                it = self.items.get(iid)
                h = self._hist(iid)
                top = h.peek() if not h.is_empty() else {}
                undo_rows.append({"itemId": iid, "title": it["title"] if it else iid, **top})
            heap_rows = [
                {"id": r["item"]["id"], "title": r["item"]["title"], "gateName": r["item"]["gateName"], "ageDays": round(r["ageDays"], 1), "due": r["due"], "daysOver": round(r["daysOver"], 1)}
                for r in self.retention_queue(8)
            ]
            return {
                "engine": "python",
                "ops": self.telemetry_log(35),
                "totalOps": self.telemetry_seq,
                "lastFocusItemId": self.last_focus_item_id,
                "counts": {
                    "searchable": len(self.by_id),
                    "totalItems": len(self.items),
                    "openReports": sum(1 for r in self.reports if r["status"] == "OPEN"),
                    "pendingDropoffs": len(self.pending_queue()),
                    "pendingClaims": len(self.claim_queue()),
                    "dueCleanup": self.due_count(),
                    "undoDepth": len(self.undo_stack),
                    "auditEntries": len(self.audit_trail),
                    "accounts": len(self.accounts.all_accounts()),
                },
                "trie": {
                    "wordCount": self.trie.word_count,
                    "reportWordCount": self.report_trie.word_count,
                    "sampleWords": merge_sort(self.vocab.keys())[:32],
                },
                "hash": {
                    "size": len(self.items),
                    "buckets": self.items.buckets_count,
                    "collisions": self.items.collisions,
                    "longestChain": self.items.longest_chain(),
                    "bucketSizes": self.items.bucket_sizes(),
                },
                "queues": {"pending": pend, "claims": claims},
                "heap": {"retentionDays": self.settings["retentionDays"], "top": heap_rows},
                "stacks": {
                    "undo": undo_rows,
                    "auditRecent": [
                        {"seq": e["seq"], "at": e["at"], "role": e["role"], "action": e["action"], "itemId": e.get("itemId")}
                        for e in self.audit_log()[:8]
                    ],
                },
            }

    # ------------------------------------------------------------------ seed & reset
    def _seed_actor(self, role: str, name: str, student_id: str) -> str:
        tok = f"__seed_{secrets.token_hex(6)}"
        self.sessions.set(tok, {
            "token": tok, "username": f"__seed_{student_id}", "name": name,
            "studentId": student_id, "role": role, "at": self.now(), "submissions": [], "_internal": True,
        })
        return tok

    def seed_demo(self) -> None:
        with self._lock:
            def ago(days: int, hours: int = 0) -> int:
                return self.now() - days * DAY - hours * HOUR

            self._quiet = True
            self._reset_memory()
            aliased: Dict[str, dict] = {}
            try:
                sys_tok = self._seed_actor("staff", "Front Desk", "STAFF-01")
                for title, cat, gate, tags, desc, d, h, secret, photo, alias in SEED_STAFF_ITEMS:
                    it = self.create_found_item(sys_tok, {
                        "title": title, "category": cat, "gate": gate, "tags": tags, "description": desc,
                        "foundAt": ago(d, h), "secret": secret, "photo": WM(photo),
                    })["item"]
                    if alias:
                        aliased[alias] = it

                for title, cat, gate, tags, desc, d, disp in SEED_ARCHIVED_ITEMS:
                    it = self.create_found_item(sys_tok, {
                        "title": title, "category": cat, "gate": gate, "tags": tags, "description": desc,
                        "foundAt": ago(d), "secret": "",
                    })["item"]
                    self.archive_item(sys_tok, it["id"], disp)

                for title, cat, gate, tags, desc, d, h, secret, photo, fname, fid in SEED_PENDING_ITEMS:
                    ftok = self._seed_actor("student", fname, fid)
                    self.create_found_item(ftok, {
                        "title": title, "category": cat, "gate": gate, "tags": tags, "description": desc,
                        "foundAt": ago(d, h), "secret": secret, "photo": WM(photo),
                    })
                    self.sessions.delete(ftok)

                for oname, oid, title, cat, gate, tags, desc, d, h, contact in SEED_MISSING_REPORTS:
                    utok = self._seed_actor("student", oname, oid)
                    self.create_report(utok, {
                        "title": title, "category": cat, "gate": gate, "tags": tags, "description": desc,
                        "lostAt": ago(d, h), "contact": contact,
                    })
                    self.sessions.delete(utok)

                raf = self._seed_actor("student", "Rafael Gomez", "24-07410")
                self.submit_claim(raf, aliased["ipad"]["id"], "it has an astronaut wallpaper and the pencil tip is worn", "rafael.gomez@school.edu")
                self.sessions.delete(raf)
                tri = self._seed_actor("student", "Trisha Mendoza", "23-06615")
                self.submit_claim(tri, aliased["pack2"]["id"], "embroidered daisy pin on front pocket with purple bottle sleeve", "trisha.mendoza@school.edu")
                self.sessions.delete(tri)
                self.sessions.delete(sys_tok)
            finally:
                self._quiet = False

            ana = self._seed_actor("student", "Ana Reyes", "24-00123")
            self.submit_claim(ana, aliased["wallet"]["id"], "folded pesos, a photo of a cat, and my student id", "ana.reyes@school.edu")
            self.sessions.delete(ana)
            jamie = self._seed_actor("student", "Jamie Cruz", "24-01234")
            self.create_report(jamie, {
                "title": "Black umbrella with wooden handle", "category": "umbrellas", "gate": "g-lib",
                "tags": "black, payong", "description": "Lost it around the library after class.",
                "lostAt": ago(3, 3), "contact": "jamie.cruz@school.edu",
            })
            self.sessions.delete(jamie)
            self.sweep_retention()
            self.search(q="", sort="newest")
            self.last_focus_item_id = "I-0046"
            self._save_disk()

    def reset_demo(self, token: Optional[str]) -> dict:
        with self._lock:
            caller = self._need(token, "staff")
            caller_copy = dict(caller)
            self.sessions = HashTable(32)
            self.sessions.set(caller_copy["token"], caller_copy)
            self.telemetry = LinkedList()
            self.telemetry_seq = 0
            self.seed_demo()
            self._record("desk", "RESET_DEMO", "Full DSA rebuild", f"Demo catalog reset by {caller['name']}")
            return self.stats()
