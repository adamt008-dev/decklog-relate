"""DeckLog Relate command line.

    python -m decklog.cli build-demo   # (re)build demo/decklog-demo.rl and sample PDFs
    python -m decklog.cli inspect      # print the live graph proof queries
    python -m decklog.cli reset        # archive data/ and start a fresh working copy
    python -m decklog.cli list-users   # user ids and whether each has a password
    python -m decklog.cli set-password <user_id>   # prompt twice, or read one line from stdin
"""
from __future__ import annotations

import argparse
import getpass
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import auth, brief, pdf, queries
from .demo import FIXTURE_MEDIA, ROOT, open_store
from .fixtures.base import DEMO
from .seed import counts

DEMO_DIR = ROOT / "demo"
JUDGE = DEMO_DIR / "decklog-demo.rl"
FIXED_TIME = "2026-12-09T12:00:00Z"  # deterministic timestamp printed on sample PDFs

INSPECT = [
    ("Locations per kind in the demo workspace",
     "MATCH (l:Location {ws: 'ws-demo'}) RETURN l.kind AS kind, count(l) AS n ORDER BY kind"),
    ("Harbor Light -> shared model -> other location -> approved finding -> source (the related-observation path)",
     """MATCH (here:Location {id: 'loc-harbor-light'})-[:HAS_EQUIPMENT]->(e:Equipment)-[:OF_MODEL]->(m:Model)
              <-[:OF_MODEL]-(oe:Equipment)<-[:HAS_EQUIPMENT]-(other:Location)
        WHERE other.id <> here.id
        MATCH (f:Finding {status: 'approved'})-[:CONCERNS]->(oe)
        MATCH (f)-[:EVIDENCED_BY]->(s:Source {status: 'approved'})
        MATCH (f)-[:FIXES|REPORTS]->(i:Issue)
        RETURN e.id AS here_equipment, m.name AS model, other.name AS other, s.id AS source, s.date AS date, i.label AS issue"""),
    ("Superseded advice (history only)",
     "MATCH (new:Finding)-[:SUPERSEDES]->(old:Finding)-[:EVIDENCED_BY]->(s:Source) "
     "MATCH (new)-[:EVIDENCED_BY]->(ns:Source) RETURN s.id AS old, old.status AS status, ns.id AS superseded_by"),
    ("Pending correction awaiting a named reviewer",
     "MATCH (f:Finding {status: 'pending'})-[:CORRECTS]->(o:Finding) MATCH (f)-[:EVIDENCED_BY]->(s:Source) "
     "MATCH (o)-[:EVIDENCED_BY]->(os:Source) RETURN s.id AS pending, os.id AS would_replace"),
    ("Same keyword, different model (the trap): chart-sync findings and their console model",
     "MATCH (f:Finding)-[:FIXES|REPORTS]->(:Issue {id: 'iss-chart-sync'}) MATCH (f)-[:CONCERNS]->(e)-[:OF_MODEL]->(m) "
     "MATCH (f)-[:EVIDENCED_BY]->(s) RETURN s.id AS source, f.status AS status, e.id AS equipment, m.name AS model ORDER BY source"),
    ("Cell-site path: Alder Ridge -> TeleView T4 -> Pine Crossing PC-03",
     """MATCH (:Location {id: 'loc-alder-ridge'})-[:HAS_EQUIPMENT]->(e)-[:OF_MODEL]->(m:Model)<-[:OF_MODEL]-(oe)
              <-[:CONCERNS]-(f:Finding {status: 'approved'})-[:EVIDENCED_BY]->(s:Source {id: 'PC-03'})
        RETURN e.id AS here_equipment, m.name AS model, oe.id AS other_equipment, s.id AS source"""),
    ("Unresolved disagreement", "MATCH (a:Finding)-[:CONFLICTS_WITH]->(b:Finding) RETURN a.id AS a, b.id AS b, a.status AS a_status, b.status AS b_status"),
]


def build_demo() -> None:
    DEMO_DIR.mkdir(exist_ok=True)
    for f in DEMO_DIR.glob("decklog-demo.rl*"):
        f.unlink()
    store = open_store(JUDGE)
    try:
        c = counts(store)["nodes"]
        print("seeded", JUDGE.relative_to(ROOT), c)
        for loc, name in (("loc-harbor-light", "harbor-light"), ("loc-alder-ridge", "alder-ridge")):
            b = store.read(lambda tx: brief.build(tx, DEMO, loc, now=FIXED_TIME))
            photo = FIXTURE_MEDIA / "HL-08.png" if b.get("photo") else None
            data, info = pdf.render(b, photo_path=str(photo) if photo else None,
                                    viewer="Malik Osei (demo technician)")
            out = DEMO_DIR / f"sample-brief-{name}.pdf"
            out.write_bytes(data)
            print("wrote", out.relative_to(ROOT), info)
    finally:
        store.close()


def inspect(path: Path) -> None:
    store = open_store(path, read_only=True)
    try:
        for title, cypher in INSPECT:
            print(f"\n## {title}\n{' '.join(cypher.split())}")
            for row in store.q(cypher):
                print("  ", row)
    finally:
        store.close()


def reset() -> None:
    data = ROOT / "data"
    if data.exists():
        dest = ROOT / f"data-archive-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        shutil.move(str(data), dest)
        print("archived previous working data to", dest.name)
    print("next server start makes a fresh working copy from", JUDGE.relative_to(ROOT))


def _data_dir(arg) -> Path:
    return Path(arg or os.environ.get("DECKLOG_DATA", ROOT / "data"))


def _users(data: Path) -> list[dict]:
    """Users from the working store (read-only). While the server holds that store open, or before its
    first start, fall back to the shipped judge store, which has the same synthetic users."""
    for path in (data / "decklog.rl", JUDGE):
        if not path.exists():
            continue
        try:
            store = open_store(path, read_only=True)
        except Exception:  # relate raises OperationalError "storage locked" while the server is running
            continue
        try:
            return store.q("MATCH (u:User) RETURN u.id AS id, u.name AS name, u.role AS role ORDER BY u.id")
        finally:
            store.close()
    return []


def list_users(data: Path) -> None:
    creds = auth.Credentials(data / "credentials.json")
    for u in _users(data):
        print(f"{u['id']:<14} {u['role']:<11} {'password set' if creds.has(u['id']) else 'no password'}  {u['name']}")


def set_password(data: Path, uid: str) -> int:
    if uid not in {u["id"] for u in _users(data)}:
        print(f"unknown user id: {uid} (see: python -m decklog.cli list-users)", file=sys.stderr)
        return 1
    if sys.stdin.isatty():
        pw = getpass.getpass("New password: ")
        if getpass.getpass("Repeat password: ") != pw:
            print("passwords do not match", file=sys.stderr)
            return 1
    else:
        pw = sys.stdin.readline().rstrip("\r\n")
    try:
        revoked = auth.set_password_and_revoke(data, uid, pw)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"password set for {uid}; {revoked} session(s) revoked")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="decklog")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build-demo")
    i = sub.add_parser("inspect")
    i.add_argument("--db", default=str(JUDGE))
    sub.add_parser("reset")
    for name in ("list-users", "set-password"):
        sp = sub.add_parser(name)
        sp.add_argument("--data", default=None, help="data dir (default ./data or DECKLOG_DATA)")
        if name == "set-password":
            sp.add_argument("user_id")
    a = ap.parse_args(argv)
    if a.cmd == "build-demo":
        build_demo()
    elif a.cmd == "inspect":
        inspect(Path(a.db))
    elif a.cmd == "reset":
        reset()
    elif a.cmd == "list-users":
        list_users(_data_dir(a.data))
    elif a.cmd == "set-password":
        return set_password(_data_dir(a.data), a.user_id)


if __name__ == "__main__":
    sys.exit(main())
