import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from decklog.demo import fresh_copy, open_store  # noqa: E402

# The shared synthetic demo password lives in the committed demo file, never in test code.
DEMO_PASSWORD = json.loads((Path(__file__).resolve().parent.parent / "demo" / "demo-credentials.json").read_text(encoding="utf-8"))["password"]


@pytest.fixture(scope="session")
def seeded_template(tmp_path_factory):
    path = tmp_path_factory.mktemp("template") / "template.rl"
    store = open_store(path)
    store.close()
    return path


@pytest.fixture(scope="session")
def credentials_template(tmp_path_factory):
    """credentials.demo.json giving every persona the demo password (hashing once keeps each test fast)."""
    from decklog.auth import Credentials
    from decklog.fixtures.base import USERS
    path = tmp_path_factory.mktemp("creds") / "credentials.demo.json"
    Credentials(path).set_many([u["id"] for u in USERS], DEMO_PASSWORD)
    return path


@pytest.fixture
def data_dir(tmp_path, credentials_template):
    """A per-test data dir that already holds the demo-mode credentials file."""
    d = tmp_path / "data"
    d.mkdir()
    shutil.copy2(credentials_template, d / "credentials.demo.json")
    return d


@pytest.fixture
def store(seeded_template, tmp_path):
    """A disposable, freshly seeded Relate store for one test."""
    s = open_store(fresh_copy(seeded_template, tmp_path / "test.rl"))
    yield s
    s.close()
