"""Comprehensive tests for pure-Python FindrStore and editable AccountStore."""
import json
import os
import tempfile
import time

import pytest

from findr_store import DAY, HOUR, STATUS, FindrStore


def make_store(tmpdir, seed=False, clock_ms=1_800_000_000_000):
    now = [clock_ms]
    data_path = os.path.join(tmpdir, "data.json")
    accounts_path = os.path.join(tmpdir, "accounts.json")
    st = FindrStore(data_path=data_path, accounts_path=accounts_path, clock=lambda: now[0], auto_seed=seed)
    st.advance = lambda ms: now.__setitem__(0, now[0] + ms)
    return st, data_path, accounts_path


def test_editable_accounts_hot_reload_and_staff_crud():
    with tempfile.TemporaryDirectory() as tmp:
        st, _, acc_path = make_store(tmp)
        staff_s = st.login("staff", "2026")
        assert staff_s["role"] == "staff"
        with pytest.raises(PermissionError):
            st.login("staff", "wrong")

        # Manual edit on disk takes effect immediately via hot-reload (no restart)
        with open(acc_path, encoding="utf-8") as f:
            rows = json.load(f)
        rows.append({"username": "custom1", "password": "secret99", "name": "Custom User", "student_id": "25-99999", "role": "student"})
        with open(acc_path, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        os.utime(acc_path, (time.time() + 5, time.time() + 5))
        c = st.login("custom1", "secret99")
        assert c["name"] == "Custom User" and c["role"] == "student"

        # Student signup always creates student role
        new_stu = st.signup("elena", "pass12", "Elena Santos", "25-12345")
        assert new_stu["role"] == "student"
        with pytest.raises(ValueError):
            st.signup("elena", "pass12", "Dup", "25-12346")

        # Staff CRUD + cannot delete/demote last staff
        st.upsert_account(staff_s["token"], {"username": "guard3", "password": "9999", "name": "Guard Three", "student_id": "STAFF-03", "role": "staff"})
        assert any(a["username"] == "guard3" for a in st.list_accounts(staff_s["token"]))
        st.delete_account(staff_s["token"], "guard3")
        st.delete_account(staff_s["token"], "guard2")
        with pytest.raises(ValueError):
            st.delete_account(staff_s["token"], "staff")  # last staff protected
        with pytest.raises(ValueError):
            st.upsert_account(staff_s["token"], {"username": "staff", "password": "2026", "name": "Front Desk", "student_id": "STAFF-01", "role": "student"})

        # Non-staff cannot list/edit accounts
        with pytest.raises(PermissionError):
            st.list_accounts(c["token"])


def test_hmac_session_rehydrates_across_restart_and_logout_revokes():
    with tempfile.TemporaryDirectory() as tmp:
        st1, data_path, acc_path = make_store(tmp)
        s = st1.login("staff", "2026")
        tok = s["token"]
        # New instance (e.g. serverless cold start) rehydrates valid HMAC token into sessions HashTable
        st2 = FindrStore(data_path=data_path, accounts_path=acc_path, auto_seed=False)
        rehydrated = st2.session(tok)
        assert rehydrated is not None and rehydrated["username"] == "staff" and rehydrated["role"] == "staff"
        st2.logout(tok)
        assert st2.session(tok) is None


def test_demo_seed_60_items_18_reports_and_persistence_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        st, data_path, acc_path = make_store(tmp, seed=True)
        stats = st.stats()
        assert stats["byStatus"][STATUS["UNCLAIMED"]] >= 45
        assert stats["byStatus"][STATUS["PENDING"]] >= 6
        assert stats["byStatus"][STATUS["CLAIM_PENDING"]] >= 3
        assert stats["byStatus"][STATUS["ARCHIVED"]] >= 4
        assert stats["total"] == 60
        assert stats["due"] >= 8
        assert st.search(q="black umbrella")["total"] == 2
        assert st.search(q="payong")["total"] == 2
        assert st.search(q="umbrela")["did_you_mean"] == "umbrella"
        assert st.search(q="scarf")["total"] == 0
        assert st.suggest("bl")[0] == "blue"
        assert all(c["count"] >= 1 for c in st.categories.values())
        photos = [it for it in st.items.values() if str(it.get("photo") or "").startswith("https://")]
        assert len(photos) >= 50
        missing = st.search_missing()
        assert missing["total"] == 18
        assert all("contact" not in r["report"] and "ownerId" not in r["report"] for r in missing["results"])
        assert st.retention_queue()[0]["item"]["title"] == "House keys with red lanyard"

        # Persistence round-trip rebuilds every DSA index
        st2 = FindrStore(data_path=data_path, accounts_path=acc_path, clock=lambda: 1_800_000_000_000, auto_seed=False)
        assert st2.stats()["total"] == 60
        assert st2.search(q="payong")["total"] == 2
        assert st2.search_missing()["total"] == 18


def test_full_lifecycle_claim_undo_cleanup_reports_and_pulse():
    with tempfile.TemporaryDirectory() as tmp:
        st, _, _ = make_store(tmp, seed=False)
        staff = st.login("staff", "2026")["token"]
        jamie = st.login("jamie", "1234")["token"]
        ana = st.login("ana", "1234")["token"]

        # Self-service found item -> hidden until verified by code
        res = st.create_found_item(jamie, {
            "title": "Red scarf", "category": "clothing", "gate": "g-main",
            "tags": "red, wool", "description": "Left on bench", "secret": "monogram JC stitched",
        })
        code = res["item"]["code"]
        assert res["item"]["status"] == STATUS["PENDING"] and len(code) == 5
        assert st.search(q="scarf")["total"] == 0
        assert len(st.pending_queue()) == 1

        # Confirm by drop-off code -> searchable + undoable
        rec = st.receive_item(staff, code)
        item_id = rec["item"]["id"]
        assert st.search(q="scarf")["total"] == 1
        st.undo(staff)
        assert st.search(q="scarf")["total"] == 0
        st.receive_item(staff, code)

        # Claim check: wrong details fail (never leak secret), right details queue for staff
        bad = st.submit_claim(ana, item_id, "blue plastic wallet with stickers")
        assert bad["ok"] is False and bad["attemptsLeft"] == 2 and "monogram" not in json.dumps(bad)
        ok_cl = st.submit_claim(ana, item_id, "it has monogram JC stitched on it", "ana@school.edu")
        assert ok_cl["ok"] is True and len(st.claim_queue()) == 1
        st.approve_claim(staff, ok_cl["claim"]["id"])
        assert st.get_item(item_id)["status"] == STATUS["CLAIMED"]
        assert st.search(q="scarf")["total"] == 0

        # Missing report + idempotent close
        r1 = st.create_report(jamie, {"title": "Silver MacBook charger", "category": "electronics", "gate": "g-lib", "tags": "charger, usb-c", "contact": "jamie-priv@x.com"})
        r2 = st.create_report(ana, {"title": "White USB-C charger", "category": "electronics", "gate": "g-lib", "tags": "charger"})
        pub = st.search_missing(q="powerbank")
        assert pub["total"] == 2 and "jamie-priv" not in json.dumps(pub)
        st.close_report(jamie, r1["report"]["id"])
        st.close_report(jamie, r1["report"]["id"])  # idempotent: must not drop r2's vocab count
        assert st.report_vocab.get("charger") == 1

        # Retention MinHeap processes oldest overdue item
        old_it = st.create_found_item(staff, {"title": "Old brass key", "category": "keys", "gate": "g-main", "foundAt": st.now() - 45 * DAY, "secret": "tag 9"})["item"]
        st.create_found_item(staff, {"title": "New green bottle", "category": "bottles", "gate": "g-gym", "foundAt": st.now() - 2 * DAY, "secret": "dent"})
        popped = st.process_oldest(staff, "donated")
        assert popped["id"] == old_it["id"] and popped["disposition"] == "donated"

        # Trace real inventory + System Pulse snapshot (silent suggest does not pollute telemetry)
        tr = st.trace_inventory()
        assert len(tr["items"]) == 1 and tr["results"]["binary"]["found"] is True
        miss = st.trace_inventory(miss=True)
        assert miss["results"]["binary"]["found"] is False
        before = len(st.telemetry_log(100))
        st.suggest("gr", silent=True)
        assert len(st.telemetry_log(100)) == before
        snap = st.pulse_snapshot()
        assert snap["totalOps"] > 0 and snap["hash"]["buckets"] >= 16 and len(snap["ops"]) >= 5

        # Reset is staff-only and preserves staff session + accounts
        with pytest.raises(PermissionError):
            st.reset_demo(jamie)
        st.reset_demo(staff)
        assert st.session(staff) is not None and st.stats()["total"] == 60


def test_security_regressions_student_id_uniqueness_pulse_privacy_hmac_and_undo():
    with tempfile.TemporaryDirectory() as tmp:
        st, data_path, acc_path = make_store(tmp, seed=True)
        staff = st.login("staff", "2026")["token"]
        jamie = st.login("jamie", "1234")["token"]

        # 1. Duplicate student_id signup or STAFF- prefix must be rejected
        with pytest.raises(ValueError):
            st.signup("impostor", "pass1234", "Fake Jamie", "24-01234")
        with pytest.raises(ValueError):
            st.signup("fake_staff", "pass1234", "Fake Staff", "STAFF-99")
        with pytest.raises(ValueError):
            st.upsert_account(staff, {
                "username": "newguy", "password": "pass1234", "name": "New Guy", "student_id": "24-01234", "role": "student"
            }, create_only=True)
        with pytest.raises(ValueError):
            st.upsert_account(staff, {
                "username": "jamie", "password": "pass1234", "name": "Overwrite", "student_id": "25-99991", "role": "student"
            }, create_only=True)

        # 2. Public pulse_snapshot must NOT leak drop-off codes, student IDs, usernames, or staff audit details
        fnd = st.create_found_item(jamie, {
            "title": "Yellow ruler set", "category": "stationery", "gate": "g-main",
            "description": "Plastic ruler in case", "secret": "cracked corner",
        })
        code = fnd["item"]["code"]
        snap = st.pulse_snapshot()
        snap_json = json.dumps(snap)
        assert code not in snap_json
        assert "24-01234" not in snap_json
        assert "24-00123" not in snap_json
        assert all("detail" not in a for a in snap["stacks"]["auditRecent"])

        # 3. HMAC secret is random per deployment (not hardcoded), logout survives restart, password change invalidates token
        assert st._hmac_key != b"findr-local-session-secret-2026"
        marco_tok = st.login("marco", "1234")["token"]
        st.logout(marco_tok)
        reloaded = FindrStore(data_path=data_path, accounts_path=acc_path, auto_seed=False)
        assert reloaded.session(marco_tok) is None

        ana_tok = reloaded.login("ana", "1234")["token"]
        assert reloaded.session(ana_tok) is not None
        reloaded.upsert_account(staff, {
            "username": "ana", "password": "newpass99", "name": "Ana Reyes", "student_id": "24-00123", "role": "student"
        }, update_only=True)
        assert reloaded.session(ana_tok) is None

        # 4. Undo of receive_item removes smart-match alerts; closing report clears unseen_alerts
        base_unseen = st.unseen_alerts(jamie)
        rep = st.create_report(jamie, {
            "title": "Yellow ruler set", "category": "stationery", "gate": "g-main",
            "tags": "ruler, yellow", "description": "Lost my ruler", "contact": "j@school.edu",
        })
        rec = st.receive_item(staff, code)
        assert rec["alerts"] >= 1
        assert st.unseen_alerts(jamie) == base_unseen + 1
        st.undo(staff)
        assert not any(a["itemId"] == fnd["item"]["id"] for a in st.alerts)
        assert st.unseen_alerts(jamie) == base_unseen
        assert st.codes.get(code) == fnd["item"]["id"]

        # Archiving pending item removes its code; undoing restores it
        st.archive_item(staff, fnd["item"]["id"], "archived")
        assert st.codes.get(code) is None
        st.undo(staff)
        assert st.codes.get(code) == fnd["item"]["id"]

        # Closing report with unread alert clears its unseen badge
        st.receive_item(staff, code)
        assert st.unseen_alerts(jamie) == base_unseen + 1
        st.close_report(jamie, rep["report"]["id"])
        assert st.unseen_alerts(jamie) == base_unseen

        # 5. Short/stopword-only secret falls back to manual check instead of permanently failing
        short_sec = st.create_found_item(staff, {
            "title": "Tiny metal key", "category": "keys", "gate": "g-main", "secret": "ID 42",
        })["item"]
        ana_new = st.login("ana", "newpass99")["token"]
        res = st.submit_claim(ana_new, short_sec["id"], "it is my locker key from room 42")
        assert res["ok"] is True and res["claim"]["manual"] is True
