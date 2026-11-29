"""Benchmark sanity and full pure-Python HTTP API integration tests."""
import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

import findr_api
import server
from findr_dsa import benchmark
from findr_store import AccountStore, FindrStore


def test_benchmark_shape_and_ordering():
    r = benchmark.run_benchmark([200, 2000, 20000], queries=30)
    assert r["sizes"] == [200, 2000, 20000] and len(r["rows"]) == 9
    worst = {row["n"]: row for row in r["rows"] if row["case"] == "worst"}
    for n, row in worst.items():
        assert row["linear"]["comparisons"] == n
        assert row["binary"]["comparisons"] < 20
        assert row["binary"]["comparisons"] < row["jump"]["comparisons"] < row["linear"]["comparisons"]
    best = [row for row in r["rows"] if row["case"] == "best"]
    assert all(row["linear"]["comparisons"] == 1 for row in best)
    assert "| n |" in benchmark.markdown_table(r)


@pytest.mark.parametrize("sizes", [[], [0], [-5], [benchmark.MAX_SIZE + 1], list(range(1, 9))])
def test_benchmark_rejects_bad_sizes(sizes):
    with pytest.raises(ValueError):
        benchmark.run_benchmark(sizes)


@pytest.fixture(scope="module")
def base():
    tmp = tempfile.mkdtemp(prefix="findr_http_test_")
    data_path = os.path.join(tmp, "data.json")
    accounts_path = os.path.join(tmp, "accounts.json")
    AccountStore(accounts_path)
    store = FindrStore(data_path=data_path, accounts_path=accounts_path, auto_seed=True)
    handler_cls = findr_api.make_handler(store)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def req(base, method, path, body=None, token=None, raw_bytes=None):
    headers = {}
    if token:
        headers["X-Findr-Token"] = token
    data = None
    if raw_bytes is not None:
        data = raw_bytes
        headers["Content-Type"] = "application/json"
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    r = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            parsed = json.loads(raw) if raw else {}
        except ValueError:
            parsed = {"raw": raw}
        return e.code, parsed


def get(base, path, token=None):
    return req(base, "GET", path, token=token)


def post(base, path, body=None, token=None):
    return req(base, "POST", path, body=body, token=token)


def test_health_bootstrap_and_search(base):
    code, h = get(base, "/api/health")
    assert code == 200 and h["ok"] and h["engine"] == "python" and h["indexed"] == 50 and h["total"] == 60

    code, boot = get(base, "/api/bootstrap")
    assert code == 200 and boot["user"] is None and len(boot["categories"]) == 11 and len(boot["gates"]) == 4

    code, r = get(base, "/api/search?q=black")
    assert code == 200 and r["total"] >= 10 and r["metrics"]["engine"] == "python"
    assert "missing" in r and r["missing"]["total"] >= 1

    code, r = get(base, "/api/search?q=umbrela")
    assert code == 200 and r["did_you_mean"] == "umbrella"

    code, sug = get(base, "/api/suggest?q=bl")
    assert code == 200 and "blue" in sug["suggestions"]


def test_window_algorithms_agree_over_http(base):
    a = get(base, "/api/search?from=0&algo=binary")[1]["ids"]
    b = get(base, "/api/search?from=0&algo=linear")[1]["ids"]
    assert a == b and len(a) == 50


def test_item_lookup_aliases_and_privacy(base):
    code, r1 = get(base, "/api/item/4?algo=binary&trace=1")
    code2, r2 = get(base, "/api/items/I-0004?algo=binary&trace=1")
    assert code == 200 and code2 == 200
    assert r1["found"] and r1["item"]["id"] == "I-0004" and r1["item"]["title"] == "Black wallet" and r1["steps"]
    assert r2["item"]["id"] == "I-0004"
    assert "secret" not in r1["item"] and "finderId" not in r1["item"]
    assert get(base, "/api/item/999")[1]["found"] is False

    code, la = get(base, "/api/items/I-0001/lookalikes")
    assert code == 200 and len(la["items"]) >= 2


def test_pulse_and_lab_endpoints(base):
    code, t = get(base, "/api/pulse/trace-items?target=46")
    assert code == 200 and len(t["items"]) == 50 and t["targetId"] == "I-0046"
    assert t["results"]["binary"]["found"] is True
    assert t["results"]["binary"]["comparisons"] < t["results"]["jump"]["comparisons"] < t["results"]["linear"]["comparisons"]
    assert t["items"][0].get("photo", "").startswith("https://")

    code, t2 = get(base, "/api/pulse/trace-items?target=I-0046")
    assert code == 200 and t2["targetNum"] == 46

    code, miss = get(base, "/api/pulse/trace-items?miss=1")
    assert code == 200 and miss["results"]["binary"]["found"] is False

    code, st = get(base, "/api/pulse/state")
    assert code == 200 and st["engine"] == "python" and st["counts"]["searchable"] == 50
    assert len(st["heap"]["top"]) >= 3 and len(st["ops"]) >= 1

    code, tr = get(base, "/api/lab/trace?n=16&target=22")
    assert code == 200 and tr["results"]["binary"]["comparisons"] < tr["results"]["linear"]["comparisons"]

    code, structs = get(base, "/api/pulse/structures")
    assert code == 200 and len(structs["structures"]) >= 8 and len(structs["tradeoffs"]) >= 4
    assert get(base, "/api/lab/structures")[0] == 200

    code, bm = get(base, "/api/pulse/benchmark?sizes=100,1000,10000")
    assert code == 200 and len(bm["rows"]) == 9


def test_auth_accounts_workflow_and_reset(base):
    # Invalid login returns 401
    code, err = post(base, "/api/auth/login", {"username": "staff", "password": "wrong"})
    assert code == 401 and "error" in err

    # Staff & student sign-in
    code, s_res = post(base, "/api/auth/login", {"username": "staff", "password": "2026"})
    assert code == 200 and s_res["role"] == "staff"
    staff_tok = s_res["token"]

    code, u_res = post(base, "/api/auth/login", {"username": "jamie", "password": "1234"})
    assert code == 200 and u_res["role"] == "student"
    jamie_tok = u_res["token"]

    # Non-staff cannot access accounts, desk, cleanup, audit, or reset
    assert get(base, "/api/accounts")[0] == 401
    assert get(base, "/api/accounts", token=jamie_tok)[0] == 403
    assert get(base, "/api/desk", token=jamie_tok)[0] == 403
    assert get(base, "/api/cleanup", token=jamie_tok)[0] == 403
    assert get(base, "/api/audit", token=jamie_tok)[0] == 403
    assert post(base, "/api/reset", {}, token=None)[0] == 401
    assert post(base, "/api/reset", {}, token=jamie_tok)[0] == 403

    # Staff CRUD on accounts
    code, accs = get(base, "/api/accounts", token=staff_tok)
    assert code == 200 and len(accs["accounts"]) >= 7
    code, created = post(base, "/api/accounts", {
        "username": "guard3", "password": "8888", "name": "Guard Three", "student_id": "STAFF-03", "role": "staff"
    }, token=staff_tok)
    assert code == 201 and created["account"]["username"] == "guard3"
    code, updated = req(base, "PUT", "/api/accounts/guard3", {"name": "Guard Three Edited", "role": "staff"}, token=staff_tok)
    assert code == 200 and updated["account"]["name"] == "Guard Three Edited"
    code, deleted = req(base, "DELETE", "/api/accounts/guard3", token=staff_tok)
    assert code == 200 and deleted["ok"] is True

    # Student self-service signup
    code, new_stu = post(base, "/api/auth/signup", {
        "username": "carlos", "password": "pass1", "name": "Carlos Tan", "studentId": "25-09999"
    })
    assert code == 201 and new_stu["role"] == "student"
    carlos_tok = new_stu["token"]

    # Student reports found item -> gets drop-off code -> staff receives -> another student claims -> staff approves -> undo
    code, found = post(base, "/api/items", {
        "title": "Mint green Casio watch", "category": "accessories", "gate": "g-main",
        "tags": "casio, green", "description": "Found by the flagpole.", "secret": "scratched clasp with J initials",
    }, token=jamie_tok)
    assert code == 201 and found["item"]["code"]
    drop_code = found["item"]["code"]
    item_id = found["item"]["id"]

    code, rec = post(base, "/api/desk/receive", {"idOrCode": drop_code}, token=staff_tok)
    assert code == 200 and rec["item"]["status"] == "UNCLAIMED"

    code, bad_claim = post(base, "/api/claims", {"itemId": item_id, "details": "completely unrelated description"}, token=carlos_tok)
    assert code == 200 and bad_claim["ok"] is False

    code, good_claim = post(base, "/api/claims", {"itemId": item_id, "details": "scratched clasp with J initials on the back", "contact": "carlos@school.edu"}, token=carlos_tok)
    assert code == 200 and good_claim["ok"] is True and "score" not in good_claim["claim"]
    claim_id = good_claim["claim"]["id"]

    code, desk = get(base, "/api/desk", token=staff_tok)
    assert code == 200 and any(c["claim"]["id"] == claim_id for c in desk["claims"])

    code, appr = post(base, f"/api/desk/claims/{claim_id}/approve", {}, token=staff_tok)
    assert code == 200 and appr["item"]["status"] == "CLAIMED"

    code, undone = post(base, "/api/desk/undo", {}, token=staff_tok)
    assert code == 200 and undone["item"]["status"] == "CLAIM_PENDING"

    # Student files and closes missing report + checks activity
    code, rep = post(base, "/api/reports", {
        "title": "Silver USB drive", "category": "electronics", "gate": "g-lib",
        "tags": "usb, flash", "description": "Left in lab 3.", "contact": "carlos@school.edu",
    }, token=carlos_tok)
    assert code == 201 and rep["report"]["id"]
    rep_id = rep["report"]["id"]
    code, act = get(base, "/api/activity", token=carlos_tok)
    assert code == 200 and any(r["report"]["id"] == rep_id for r in act["reports"])
    assert post(base, f"/api/reports/{rep_id}/close", {}, token=carlos_tok)[0] == 200

    # Cleanup + Audit
    code, cl = get(base, "/api/cleanup", token=staff_tok)
    assert code == 200 and cl["due"] >= 1
    code, ret = post(base, "/api/cleanup/retention", {"days": 45}, token=staff_tok)
    assert code == 200 and ret["retentionDays"] == 45
    code, aud = get(base, "/api/audit", token=staff_tok)
    assert code == 200 and len(aud["entries"]) >= 5

    # Staff reset keeps staff session valid and restores 60 items
    code, rst = post(base, "/api/reset", {}, token=staff_tok)
    assert code == 200 and rst["stats"]["total"] == 60
    assert get(base, "/api/bootstrap", token=staff_tok)[1]["user"]["role"] == "staff"

    # Logout revokes token
    assert post(base, "/api/auth/logout", {}, token=carlos_tok)[0] == 200
    assert get(base, "/api/activity", token=carlos_tok)[0] == 401


@pytest.mark.parametrize("path", [
    "/api/search?from=abc", "/api/search?from=Infinity", "/api/search?algo=quantum", "/api/search?sort=random", "/api/search?from=10&to=5",
    "/api/item/notanumber", "/api/items/notanumber",
    "/api/lab/trace?n=0&target=1", "/api/lab/trace?n=999&target=1", "/api/lab/trace?n=Infinity&target=1", "/api/lab/trace?n=10",
    "/api/pulse/benchmark?sizes=999999999",
])
def test_bad_requests_get_400_not_500(base, path):
    code, body = get(base, path)
    assert code == 400 and "error" in body


def test_http_regressions_login_401_non_scalar_400_and_accounts_post_put(base):
    staff_tok = post(base, "/api/auth/login", {"username": "staff", "password": "2026"})[1]["token"]
    # Wrong password returns 401 even when caller sends a valid X-Findr-Token header
    code, _ = post(base, "/api/auth/login", {"username": "staff", "password": "wrong"}, token=staff_tok)
    assert code == 401

    # Non-scalar / invalid types return 400, never 500
    assert post(base, "/api/items", {"title": "Test item", "category": "keys", "gate": "g-main", "foundAt": [1]}, token=staff_tok)[0] == 400
    assert post(base, "/api/items", {"title": "Test item", "category": "keys", "gate": "g-main", "photo": "javascript:alert(1)"}, token=staff_tok)[0] == 400
    assert post(base, "/api/cleanup/retention", {"days": [45]}, token=staff_tok)[0] == 400

    # POST /api/accounts rejects duplicate username; PUT /api/accounts/<missing> returns 404
    assert post(base, "/api/accounts", {
        "username": "jamie", "password": "9999", "name": "Dup", "student_id": "25-77777", "role": "student"
    }, token=staff_tok)[0] == 400
    assert req(base, "PUT", "/api/accounts/nobody_here", {"name": "Ghost", "student_id": "25-77778", "role": "student"}, token=staff_tok)[0] == 404


def test_security_bad_json_oversized_and_path_traversal(base):
    assert get(base, "/api/nope")[0] == 404
    assert get(base, "/../../etc/passwd")[0] == 404
    assert get(base, "/backend/accounts.json")[0] == 404

    code, body = req(base, "POST", "/api/auth/login", raw_bytes=b"{not-valid-json")
    assert code == 400 and "error" in body

    import http.client
    import urllib.parse

    parsed = urllib.parse.urlparse(base)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
    conn.putrequest("POST", "/api/auth/login")
    conn.putheader("Content-Type", "application/json")
    conn.putheader("Content-Length", str(2 * 1024 * 1024 + 64))
    conn.endheaders()
    resp = conn.getresponse()
    body = json.loads(resp.read().decode("utf-8"))
    conn.close()
    assert resp.status == 413 and "error" in body


def test_pulse_concurrent_requests_are_thread_safe(base):
    errors = []

    def worker(i):
        try:
            for j in range(12):
                code, _ = get(base, f"/api/search?q=black&algo={'binary' if j % 2 == 0 else 'linear'}")
                assert code == 200
                code, st = get(base, "/api/pulse/state")
                assert code == 200 and st["engine"] == "python"
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert not errors
