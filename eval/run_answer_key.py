"""Run the 20-case answer key against a fresh seeded store through the public API.

    python eval/run_answer_key.py          # prints totals, writes eval/RESULTS.md

Each case signs in as its actor (server-issued session), calls the same endpoint the
app uses, and compares returned source IDs with the expected and forbidden lists.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from decklog.auth import demo_password  # noqa: E402
from decklog.server import DEMO_CREDENTIALS, create_app  # noqa: E402

KEY = ROOT / "eval" / "answer_key.json"


def _client(app, uid, cache):
    if uid not in cache:
        c = TestClient(app)
        assert c.post("/api/session", json={"user_id": uid, "password": demo_password(DEMO_CREDENTIALS)}).status_code == 200
        cache[uid] = c
    return cache[uid]


def run_case(c, case) -> dict:
    k, actual, located, raw, status = case["kind"], [], {}, "", 200
    extra_fail = []
    if k in ("brief_local", "brief_related", "brief_conflicts"):
        r = c.get(f"/api/brief/{case['loc']}"); status, raw = r.status_code, r.text
        b = r.json()
        if k == "brief_conflicts":
            for x in b["conflicts"]:
                actual += [x["a_sid"], x["b_sid"]]; located[x["a_sid"]] = located[x["b_sid"]] = b["location"]["name"]
        else:
            lines = b["local"] if k == "brief_local" else b["related"]
            actual = [l["sid"] for l in lines]; located = {l["sid"]: l["location"] for l in lines}
            retired = {x["sid"]: x["superseded_by"] for x in b["retired"]}
            for sid, by in case.get("expect_retired", {}).items():
                if retired.get(sid) != by:
                    extra_fail.append(f"{sid} not shown as superseded by {by}")
        for sid in case.get("forbid_current", []):
            if sid in actual:
                extra_fail.append(f"{sid} returned as current advice")
    elif k == "search":
        r = c.get("/api/search", params={"q": case["q"]}); status, raw = r.status_code, r.text
        res = r.json()
        actual = [x["sid"] for x in res["results"]]; located = {x["sid"]: x["location"] for x in res["results"]}
        for sid in case.get("forbid_current", []):
            if sid in actual:
                extra_fail.append(f"{sid} returned as current advice")
    elif k == "source":
        r = c.get(f"/api/sources/{case['sid']}"); status, raw = r.status_code, r.text
        if r.status_code == 200:
            actual = [r.json()["sid"]]; located = {r.json()["sid"]: r.json()["location"]}
    elif k == "ask":
        r = c.get("/api/ask", params={"loc": case["loc"], "q": case["q"]}); status, raw = r.status_code, r.text
        for m in r.json()["matches"]:
            actual += [e["sid"] for e in m["evidence"]]
            if case.get("expect_empty_for") == m["equipment_id"] and m["evidence"]:
                extra_fail.append(f"{m['equipment_id']} unexpectedly has evidence")
        if case.get("expect_empty_for") and not any(m["equipment_id"] == case["expect_empty_for"] for m in r.json()["matches"]):
            extra_fail.append(f"{case['expect_empty_for']} not recognised as installed equipment")
    elif k == "path":
        r = c.get("/api/path", params={"loc": case["loc"], "sid": case["sid"]}); status, raw = r.status_code, r.text
        for p in r.json().get("paths", []):
            actual += p["ids"] + [p["sid"]]
    elif k == "pdf":
        from pypdf import PdfReader
        r = c.get(f"/api/brief/{case['loc']}.pdf"); status = r.status_code
        reader = PdfReader(io.BytesIO(r.content))
        raw = reader.pages[0].extract_text()
        if len(reader.pages) != 1:
            extra_fail.append(f"{len(reader.pages)} pages")
        actual = [t for t in case["expect"] if t in raw]
    missing = [e for e in case["expect"] if e not in actual]
    forbidden = [f for f in case["forbid"] if f in raw]
    misplaced = [e for e in case["expect"] if case.get("location") and e in located and located[e] != case["location"]]
    want_status = case.get("expect_status", 200)
    if status != want_status:
        extra_fail.append(f"HTTP {status}, expected {want_status}")
    ok = not (missing or forbidden or misplaced or extra_fail)
    reason = "; ".join(filter(None, [
        missing and f"missing {missing}", forbidden and f"forbidden present {forbidden}",
        misplaced and f"wrong location {misplaced}", *extra_fail]))
    return {"id": case["id"], "group": case["group"], "domain": case["domain"], "actor": case["actor"],
            "kind": k, "expect": case["expect"], "forbid": case["forbid"],
            "actual": sorted(set(actual))[:12], "pass": ok, "reason": reason}


def run(write: bool = True) -> list[dict]:
    cases = json.loads(KEY.read_text())["cases"]
    with tempfile.TemporaryDirectory() as d:
        app = create_app(Path(d) / "key.rl", Path(d) / "data", demo_login=True)
        try:
            cache = {}
            results = [run_case(_client(app, c["actor"], cache), c) for c in cases]
        finally:
            app.state.store.close()
    if write:
        passed = sum(r["pass"] for r in results)
        lines = ["# Answer-key results", "",
                 f"Generated by `python eval/run_answer_key.py` against a fresh seeded store. "
                 f"**{passed} of {len(results)} passed.**", "",
                 "| Case | Group | Domain | Actor | Query | Expected | Forbidden | Actual IDs | Result |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for r in results:
            lines.append(f"| {r['id']} | {r['group']} | {r['domain']} | {r['actor']} | {r['kind']} | "
                         f"{', '.join(r['expect']) or '(none)'} | {', '.join(r['forbid']) or '-'} | "
                         f"{', '.join(r['actual']) or '(none)'} | {'PASS' if r['pass'] else 'FAIL: ' + r['reason']} |")
        (ROOT / "eval" / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return results


if __name__ == "__main__":
    res = run()
    for r in res:
        print(f"{r['id']} {'PASS' if r['pass'] else 'FAIL'} {r['reason']}")
    by = {}
    for r in res:
        by.setdefault(r["group"], [0, 0])[0 if r["pass"] else 1] += 1
    print("totals:", {g: f"{p} pass / {f} fail" for g, (p, f) in by.items()},
          f"overall {sum(r['pass'] for r in res)}/{len(res)}")
    sys.exit(0 if all(r["pass"] for r in res) else 1)
