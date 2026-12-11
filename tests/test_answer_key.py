"""The 20-case answer key must pass in full (see eval/RESULTS.md for the table)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))


def test_answer_key_all_pass():
    from run_answer_key import run
    results = run(write=False)
    assert len(results) == 20
    failed = [(r["id"], r["reason"]) for r in results if not r["pass"]]
    assert not failed, failed
