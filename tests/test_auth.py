"""Sign-in: password check, lockout, session expiry and revocation, demo versus non-demo mode."""
import json

import pytest
from conftest import DEMO_PASSWORD
from fastapi.testclient import TestClient

from decklog import auth
from decklog.demo import fresh_copy
from decklog.server import create_app

DAY = 24 * 3600


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, seconds):
        self.t += seconds


@pytest.fixture
def clock():
    return Clock()


def make_app(seeded_template, tmp_path, **kw):
    return create_app(fresh_copy(seeded_template, tmp_path / "auth.rl"), tmp_path / "data", **kw)


@pytest.fixture
def app(seeded_template, tmp_path, clock):
    a = make_app(seeded_template, tmp_path, demo_login=True, clock=clock)
    yield a
    a.state.store.close()


def post(c, uid, pw):
    return c.post("/api/session", json={"user_id": uid, "password": pw})


def test_wrong_password_is_401_and_issues_no_cookie(app):
    c = TestClient(app)
    r = post(c, "tech-rosa", "not the password")
    assert r.status_code == 401 and r.json() == {"error": "bad_credentials"}
    assert "set-cookie" not in r.headers and not c.cookies
    assert c.get("/api/me").status_code == 401


def test_unknown_user_and_missing_credential_look_identical(app, tmp_path):
    c = TestClient(app)
    wrong = post(c, "tech-rosa", "not the password")
    unknown = post(c, "nobody-here", DEMO_PASSWORD)
    assert (unknown.status_code, unknown.json()) == (wrong.status_code, wrong.json()) == (401, {"error": "bad_credentials"})
    for body in ({"user_id": "tech-rosa"}, {"user_id": "tech-rosa", "password": 7}, {"user_id": 5, "password": "x"}):
        r = c.post("/api/session", json=body)
        assert r.status_code == 401 and r.json() == {"error": "bad_credentials"}, body
    # a real user with no credential row behaves the same
    app.state.credentials.data.pop("rev-uma")
    auth._atomic_write(app.state.credentials.path, app.state.credentials.data)
    r = post(c, "rev-uma", DEMO_PASSWORD)
    assert r.status_code == 401 and r.json() == {"error": "bad_credentials"}


def test_correct_password_signs_in_with_secure_attributes(app):
    c = TestClient(app)
    r = post(c, "tech-rosa", DEMO_PASSWORD)
    assert r.status_code == 200 and r.json()["id"] == "tech-rosa"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" not in cookie.replace("samesite=strict", "")
    assert c.get("/api/me").json()["id"] == "tech-rosa"
    s = TestClient(app, base_url="https://testserver")
    assert "secure" in post(s, "tech-rosa", DEMO_PASSWORD).headers["set-cookie"].lower().split("; ")


def test_five_failures_lock_the_user_until_the_clock_advances(app, clock):
    c = TestClient(app)
    for _ in range(5):
        assert post(c, "tech-rosa", "wrong wrong wrong").status_code == 401
    r = post(c, "tech-rosa", DEMO_PASSWORD)  # correct, but locked
    assert r.status_code == 429
    assert r.json()["error"] == "too_many_attempts" and 0 < r.json()["retry_after"] <= 300
    assert not c.cookies
    assert post(c, "tech-malik", DEMO_PASSWORD).status_code == 200  # other users unaffected
    clock.advance(299)
    assert post(c, "tech-rosa", DEMO_PASSWORD).status_code == 429
    clock.advance(2)
    assert post(c, "tech-rosa", DEMO_PASSWORD).status_code == 200


def test_failures_outside_the_window_do_not_add_up(app, clock):
    c = TestClient(app)
    for _ in range(4):
        post(c, "tech-rosa", "wrong wrong wrong")
    clock.advance(301)
    for _ in range(4):
        assert post(c, "tech-rosa", "wrong wrong wrong").status_code == 401
    assert post(c, "tech-rosa", DEMO_PASSWORD).status_code == 200


def test_session_expires_after_fourteen_days(app, clock):
    c = TestClient(app)
    assert post(c, "tech-rosa", DEMO_PASSWORD).status_code == 200
    clock.advance(14 * DAY - 60)
    assert c.get("/api/me").status_code == 200
    clock.advance(120)
    assert c.get("/api/me").status_code == 401
    assert not app.state.sessions.data


def test_sessions_file_stores_hashes_not_tokens(app, tmp_path):
    c = TestClient(app)
    post(c, "tech-rosa", DEMO_PASSWORD)
    token = c.cookies.get("dl_session")
    raw = (tmp_path / "data" / "sessions.json").read_text()
    assert token and token not in raw
    saved = json.loads(raw)
    assert list(saved.values())[0]["uid"] == "tech-rosa" and len(next(iter(saved))) == 64


def test_issue_prunes_expired_and_caps_total(tmp_path, clock):
    s = auth.Sessions(tmp_path / "s.json", clock)
    old = s.issue("tech-rosa")
    clock.advance(15 * DAY)
    s.issue("tech-malik")
    assert s.get(old) is None and len(s.data) == 1
    for _ in range(auth.MAX_SESSIONS + 20):
        clock.advance(1)
        last = s.issue("tech-malik")
    assert len(s.data) == auth.MAX_SESSIONS and s.get(last) == "tech-malik"


def test_set_password_revokes_existing_sessions_and_new_password_works(seeded_template, tmp_path):
    data = tmp_path / "data"
    a = make_app(seeded_template, tmp_path, demo_login=False)
    try:
        for uid in ("tech-rosa", "tech-malik"):
            auth.set_password_and_revoke(data, uid, "first operator password")
        c, other = TestClient(a), TestClient(a)
        post(c, "tech-rosa", "first operator password")
        post(other, "tech-malik", "first operator password")
        revoked = auth.set_password_and_revoke(data, "tech-rosa", "a brand new passphrase")  # as the CLI does
        assert revoked == 1
        assert c.get("/api/me").status_code == 401 and other.get("/api/me").status_code == 200
        assert post(TestClient(a), "tech-rosa", "first operator password").status_code == 401
        assert post(TestClient(a), "tech-rosa", "a brand new passphrase").status_code == 200
    finally:
        a.state.store.close()


def test_set_password_enforces_a_minimum_length(tmp_path):
    creds = auth.Credentials(tmp_path / "credentials.json")
    with pytest.raises(ValueError):
        creds.set_password("tech-rosa", "short")
    assert not creds.exists()


def test_non_demo_mode_hides_personas_and_creates_no_credentials(seeded_template, tmp_path):
    a = make_app(seeded_template, tmp_path, demo_login=False)
    try:
        c = TestClient(a)
        assert c.get("/api/personas").json() == {"demo": False, "personas": []}
        assert not (tmp_path / "data" / "credentials.json").exists()
        assert not (tmp_path / "data" / "credentials.demo.json").exists()
        assert post(c, "tech-rosa", DEMO_PASSWORD).status_code == 401
        auth.set_password_and_revoke(tmp_path / "data", "tech-rosa", "operator chosen secret")
        assert post(c, "tech-rosa", "operator chosen secret").status_code == 200
    finally:
        a.state.store.close()


def test_demo_mode_lists_personas_and_hint(app):
    r = TestClient(app).get("/api/personas").json()
    assert r["demo"] is True and r["password_hint"] == DEMO_PASSWORD
    assert {p["id"] for p in r["personas"]} >= {"tech-rosa", "rev-ines", "tech-tam"}
    assert set(r["personas"][0]) == {"id", "name", "role", "ws", "workspace"}


def test_demo_mode_follows_the_environment_variable(seeded_template, tmp_path, monkeypatch):
    monkeypatch.setenv("DECKLOG_DEMO_LOGIN", "1")
    a = make_app(seeded_template, tmp_path)
    try:
        assert a.state.demo_login is True and (tmp_path / "data" / "credentials.demo.json").exists()
    finally:
        a.state.store.close()


def test_credentials_file_never_holds_the_plaintext_password(app, tmp_path):
    text = (tmp_path / "data" / "credentials.demo.json").read_text()
    assert DEMO_PASSWORD not in text
    saved = json.loads(text)
    assert set(saved) >= {"tech-rosa", "rev-ines"}
    assert all(set(v) == {"salt", "hash"} for v in saved.values())
    assert len({v["salt"] for v in saved.values()}) == len(saved)  # a fresh salt per user
    assert all(len(bytes.fromhex(v["salt"])) == 16 for v in saved.values())


def test_old_format_sessions_file_loads_empty(seeded_template, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "sessions.json").write_text(json.dumps({"plain-old-token": "tech-rosa"}))
    s = auth.Sessions(data / "sessions.json")
    assert s.data == {} and s.get("plain-old-token") is None
    a = make_app(seeded_template, tmp_path, demo_login=True)  # and the server starts and signs in normally
    try:
        c = TestClient(a)
        c.cookies.set("dl_session", "plain-old-token")
        assert c.get("/api/me").status_code == 401
        assert post(c, "tech-rosa", DEMO_PASSWORD).status_code == 200
    finally:
        a.state.store.close()


def test_garbage_sessions_file_does_not_crash(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{not json")
    assert auth.Sessions(p).data == {}


def test_logout_still_ends_the_session(app):
    c = TestClient(app)
    post(c, "tech-rosa", DEMO_PASSWORD)
    c.headers["X-DeckLog-User"] = "tech-rosa"
    assert c.post("/api/logout").status_code == 200
    assert c.get("/api/me").status_code == 401


# ----------------------------------------------------------- mode separation ---
def test_demo_password_is_refused_after_switching_to_non_demo_mode(seeded_template, tmp_path):
    a = make_app(seeded_template, tmp_path, demo_login=True)
    assert post(TestClient(a), "tech-rosa", DEMO_PASSWORD).status_code == 200
    a.state.store.close()
    data = tmp_path / "data"
    assert (data / "credentials.demo.json").exists() and not (data / "credentials.json").exists()
    b = make_app(seeded_template, tmp_path, demo_login=False)  # same data dir, demo mode off
    try:
        assert post(TestClient(b), "tech-rosa", DEMO_PASSWORD).status_code == 401
        auth.set_password_and_revoke(data, "tech-rosa", "operator chosen secret")
        assert post(TestClient(b), "tech-rosa", DEMO_PASSWORD).status_code == 401
        assert post(TestClient(b), "tech-rosa", "operator chosen secret").status_code == 200
    finally:
        b.state.store.close()


def test_demo_mode_ignores_operator_credentials(seeded_template, tmp_path):
    auth.set_password_and_revoke(tmp_path / "data", "tech-rosa", "operator chosen secret")
    a = make_app(seeded_template, tmp_path, demo_login=True)
    try:
        assert post(TestClient(a), "tech-rosa", "operator chosen secret").status_code == 401
        assert post(TestClient(a), "tech-rosa", DEMO_PASSWORD).status_code == 200
    finally:
        a.state.store.close()


def test_startup_refuses_credentials_that_accept_the_demo_password(seeded_template, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    auth.Credentials(data / "credentials.json").set_many(["tech-rosa"], DEMO_PASSWORD)  # what the old demo start wrote
    with pytest.raises(auth.DemoCredentialsInUse, match="tech-rosa"):
        make_app(seeded_template, tmp_path, demo_login=False)
    auth.Credentials(data / "credentials.json").set_password("tech-rosa", "operator chosen secret")
    make_app(seeded_template, tmp_path, demo_login=False).state.store.close()  # fixed, so it starts (and the refused start left no store lock behind)


def test_main_exits_2_when_credentials_accept_the_demo_password(tmp_path, monkeypatch, capsys):
    from decklog import server
    data = tmp_path / "data"
    data.mkdir()
    auth.Credentials(data / "credentials.json").set_many(["tech-rosa"], DEMO_PASSWORD)
    monkeypatch.setattr("sys.argv", ["decklog.server", "--data", str(data), "--db", str(tmp_path / "x.rl")])
    monkeypatch.delenv("DECKLOG_DEMO_LOGIN", raising=False)
    with pytest.raises(SystemExit) as e:
        server.main()
    assert e.value.code == 2 and "demo password" in capsys.readouterr().err


# ------------------------------------------------------------------ limiter ---
def test_concurrent_wrong_guesses_are_capped_at_the_failure_limit(app, monkeypatch):
    import threading
    import time
    calls, lock = [], threading.Lock()

    def slow_verify(uid, pw):
        with lock:
            calls.append(uid)
        time.sleep(0.3)  # keep every reserved attempt in flight while the rest arrive
        return False
    monkeypatch.setattr(app.state.credentials, "verify", slow_verify)
    n, codes, gate = 20, [], threading.Barrier(20)

    def guess():
        c = TestClient(app)
        gate.wait()
        r = post(c, "tech-rosa", "wrong wrong wrong")
        with lock:
            codes.append(r.status_code)
    threads = [threading.Thread(target=guess) for _ in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) <= auth.MAX_FAILS
    assert codes.count(401) == len(calls) and codes.count(429) == n - len(calls)


def test_lockout_is_per_client_address(seeded_template, tmp_path, clock):
    a = make_app(seeded_template, tmp_path, demo_login=True, clock=clock)
    try:
        attacker, owner = TestClient(a, client=("203.0.113.9", 5000)), TestClient(a, client=("198.51.100.4", 5000))
        for _ in range(5):
            assert post(attacker, "tech-rosa", "wrong wrong wrong").status_code == 401
        assert post(attacker, "tech-rosa", DEMO_PASSWORD).status_code == 429
        assert post(owner, "tech-rosa", DEMO_PASSWORD).status_code == 200  # the real user is not locked out
    finally:
        a.state.store.close()


def test_forwarded_for_header_does_not_change_the_client_address(app):
    c = TestClient(app, client=("203.0.113.9", 5000))
    for i in range(5):
        post_ = c.post("/api/session", json={"user_id": "tech-rosa", "password": "wrong wrong wrong"},
                       headers={"X-Forwarded-For": f"10.0.0.{i}"})
        assert post_.status_code == 401
    r = c.post("/api/session", json={"user_id": "tech-rosa", "password": DEMO_PASSWORD},
               headers={"X-Forwarded-For": "10.9.9.9"})
    assert r.status_code == 429


def test_password_spraying_from_one_address_trips_the_address_limit(app, clock):
    c = TestClient(app, client=("203.0.113.9", 5000))
    for i in range(auth.ADDR_MAX_FAILS):
        assert post(c, f"user-{i}", "wrong wrong wrong").status_code == 401
    r = post(c, "tech-malik", DEMO_PASSWORD)  # a valid account, but this address is now locked
    assert r.status_code == 429 and r.json()["error"] == "too_many_attempts"
    assert post(TestClient(app, client=("198.51.100.4", 1)), "tech-malik", DEMO_PASSWORD).status_code == 200
    clock.advance(auth.LOCK_SECONDS + 1)
    assert post(c, "tech-malik", DEMO_PASSWORD).status_code == 200


def test_limiter_success_clears_that_pairs_failures_and_maps_stay_bounded(clock):
    lim = auth.LoginLimiter(clock)
    for _ in range(4):
        assert lim.acquire("a", "u") == 0
        lim.release("a", "u", False)
    assert lim.acquire("a", "u") == 0
    lim.release("a", "u", True)
    assert not lim.users.fails
    for i in range(auth.MAX_TRACKED_USERS + 50):
        lim.acquire(f"h{i}", "u")
        lim.release(f"h{i}", "u", False)
    assert len(lim.users.fails) <= auth.MAX_TRACKED_USERS and not lim.users.inflight


# ------------------------------------------------- account throttle, IPv6, proxies ---
def test_distributed_guessing_hits_the_account_throttle_but_never_locks(app, clock):
    n = iter(range(1, 1000))

    def addr():
        i = next(n)
        return TestClient(app, client=(f"10.1.{i // 250}.{i % 250 + 1}", 4000))
    for _ in range(auth.ACCT_THRESHOLD + 1):  # a different address each time: no (address, user) lock ever trips
        assert post(addr(), "tech-rosa", "wrong wrong wrong").status_code == 401
    waits = []
    while len(waits) < 6:
        r = post(addr(), "tech-rosa", "wrong wrong wrong")
        if r.status_code == 429:
            assert r.json()["error"] == "too_many_attempts"
            waits.append(r.json()["retry_after"])
            clock.advance(waits[-1])
        else:
            assert r.status_code == 401
    assert waits == [2, 4, 8, 16, 30, 30]  # progressive, capped at 30 s, never a multi-minute lock
    assert post(addr(), "tech-malik", DEMO_PASSWORD).status_code == 200  # other accounts are unaffected
    assert post(addr(), "tech-rosa", "wrong wrong wrong").status_code == 401  # allowed (delay had passed), starts 30 s
    clock.advance(1)
    r = post(addr(), "tech-rosa", DEMO_PASSWORD)
    assert r.status_code == 429 and r.json()["retry_after"] == 29  # even the right password waits out the delay
    clock.advance(29)
    assert post(addr(), "tech-rosa", DEMO_PASSWORD).status_code == 200  # the correct password works once it passes
    for _ in range(3):  # success cleared the throttle
        assert post(addr(), "tech-rosa", "wrong wrong wrong").status_code == 401


def test_account_throttle_forgets_failures_after_the_window(clock):
    lim = auth.LoginLimiter(clock)
    for i in range(auth.ACCT_THRESHOLD):
        assert lim.acquire(f"10.0.0.{i}", "u") == 0
        lim.release(f"10.0.0.{i}", "u", False)
    assert lim.acquire("10.0.1.1", "u") == 0  # first attempt past the threshold is let through...
    assert lim.acquire("10.0.1.2", "u") == auth.ACCT_DELAY_FIRST  # ...and starts the delay
    lim.release("10.0.1.1", "u", False)
    clock.advance(auth.ACCT_WINDOW + 1)
    assert lim.acquire("10.0.1.3", "u") == 0 and not lim.accts.delay


def test_ipv6_addresses_in_one_slash_64_share_a_bucket(clock):
    assert auth.bucket_address("2001:db8:1:2::1") == auth.bucket_address("2001:db8:1:2:ffff:1:2:3")
    assert auth.bucket_address("2001:db8:1:2::1") != auth.bucket_address("2001:db8:1:3::1")
    assert auth.bucket_address("203.0.113.9") == "203.0.113.9" and auth.bucket_address("not-an-ip") == "not-an-ip"
    lim = auth.LoginLimiter(clock)
    for _ in range(auth.MAX_FAILS):
        assert lim.acquire("2001:db8:1:2::1", "u") == 0
        lim.release("2001:db8:1:2::1", "u", False)
    assert lim.acquire("2001:db8:1:2:aaaa::7", "u") > 0  # same /64: locked together
    assert lim.acquire("2001:db8:1:3::1", "u") == 0  # a different /64 is not


def test_forwarded_for_is_ignored_from_an_untrusted_peer():
    nets = auth.parse_trusted_proxies("10.0.0.0/8")
    assert auth.client_address("203.0.113.50", "198.51.100.1", nets) == "203.0.113.50"
    assert auth.client_address("203.0.113.50", "198.51.100.1", []) == "203.0.113.50"  # default: nobody trusted


def test_forwarded_for_is_honoured_from_a_trusted_proxy_rightmost_untrusted_entry():
    nets = auth.parse_trusted_proxies("10.0.0.0/8, 192.168.1.1")
    assert auth.client_address("10.0.0.5", "203.0.113.9", nets) == "203.0.113.9"
    assert auth.client_address("10.0.0.5", "6.6.6.6, 203.0.113.9", nets) == "203.0.113.9"  # spoofed left entry loses
    assert auth.client_address("10.0.0.5", "6.6.6.6, 203.0.113.9, 192.168.1.1, 10.0.0.7", nets) == "203.0.113.9"
    assert auth.client_address("10.0.0.5", "10.0.0.7", nets) == "10.0.0.5"  # only proxies listed: keep the peer
    assert auth.client_address("10.0.0.5", "garbage", nets) == "10.0.0.5"
    assert auth.client_address("10.0.0.5", None, nets) == "10.0.0.5"
    with pytest.raises(auth.ConfigError):
        auth.parse_trusted_proxies(["10.0.0.0/8", "not-an-address"])


def test_trusted_proxy_setting_applies_to_login_limits(seeded_template, tmp_path, data_dir, monkeypatch):
    monkeypatch.setenv("DECKLOG_TRUSTED_PROXIES", "10.0.0.0/8")
    a = create_app(fresh_copy(seeded_template, tmp_path / "px.rl"), data_dir, demo_login=True)
    try:
        proxy = TestClient(a, client=("10.0.0.5", 4000))
        for i in range(auth.MAX_FAILS):  # one real client behind the proxy, spoofing a different left-most entry each time
            r = proxy.post("/api/session", json={"user_id": "tech-rosa", "password": "wrong wrong wrong"},
                           headers={"X-Forwarded-For": f"6.6.6.{i}, 203.0.113.9"})
            assert r.status_code == 401
        h = {"X-Forwarded-For": "7.7.7.7, 203.0.113.9"}
        r = proxy.post("/api/session", json={"user_id": "tech-rosa", "password": DEMO_PASSWORD}, headers=h)
        assert r.status_code == 429  # 203.0.113.9 is locked for this user, whatever the spoofed entry says
        other = {"X-Forwarded-For": "203.0.113.77"}  # a different real client behind the same proxy
        r = proxy.post("/api/session", json={"user_id": "tech-rosa", "password": DEMO_PASSWORD}, headers=other)
        assert r.status_code == 200
    finally:
        a.state.store.close()


# ------------------------------------------- known clients, eviction, split headers ---
def test_known_address_skips_the_account_delay_but_an_unknown_one_does_not(app, tmp_path, clock):
    real = TestClient(app, client=("198.51.100.4", 4000))
    assert post(real, "tech-rosa", DEMO_PASSWORD).status_code == 200  # the real user signs in from their usual address
    n = iter(range(1, 1000))

    def stranger():
        i = next(n)
        return TestClient(app, client=(f"10.1.{i // 250}.{i % 250 + 1}", 4000))
    for _ in range(auth.ACCT_THRESHOLD + 1):  # distributed guessing trips the account-wide throttle
        assert post(stranger(), "tech-rosa", "wrong wrong wrong").status_code == 401
    assert post(stranger(), "tech-rosa", DEMO_PASSWORD).status_code == 429  # an unknown address is delayed
    assert post(real, "tech-rosa", DEMO_PASSWORD).status_code == 200  # the known one is not, and no clock advance
    text = (tmp_path / "data" / "known_clients.json").read_text()
    assert "tech-rosa" not in text and "198.51.100.4" not in text  # hashed keys only
    # the exemption does not cover the pair's own 5-failure lock
    for _ in range(auth.MAX_FAILS):
        assert post(real, "tech-rosa", "wrong wrong wrong").status_code == 401
    assert post(real, "tech-rosa", DEMO_PASSWORD).status_code == 429


def test_known_clients_persist_and_expire(tmp_path, clock):
    path = tmp_path / "known.json"
    k = auth.KnownClients(path, clock)
    k.add("2001:db8:1:2::1", "tech-rosa")
    again = auth.KnownClients(path, clock)  # a restart
    assert again.has("2001:db8:1:2:9::9", "tech-rosa") and not again.has("2001:db8:1:2::1", "tech-malik")
    clock.advance(auth.KNOWN_TTL + 1)
    assert not again.has("2001:db8:1:2::1", "tech-rosa")


def test_flooding_with_made_up_ids_does_not_clear_an_active_lock_or_delay(clock):
    lim = auth.LoginLimiter(clock)
    for _ in range(auth.MAX_FAILS):  # lock the pair (203.0.113.1, u)
        assert lim.acquire("203.0.113.1", "u") == 0
        lim.release("203.0.113.1", "u", False)
    for i in range(auth.ACCT_THRESHOLD - auth.MAX_FAILS):  # the lock's 5 failures count too: trip the delay
        assert lim.acquire(f"10.9.0.{i}", "u") == 0
        lim.release(f"10.9.0.{i}", "u", False)
    assert lim.acquire("10.9.1.1", "u") == 0 and lim.acquire("10.9.1.2", "u") > 0
    lim.release("10.9.1.1", "u", False)
    for i in range(auth.MAX_TRACKED_USERS + 50):
        a = f"172.16.{i // 250}.{i % 250 + 1}"
        assert lim.acquire(a, f"ghost-{i}", exists=False) == 0  # made-up ids: per-address cap only
        lim.release(a, f"ghost-{i}", False, exists=False)
        b = f"172.17.{i // 250}.{i % 250 + 1}"
        assert lim.acquire(b, f"decoy-{i}") == 0  # even real-looking ids cannot push the active entries out
        lim.release(b, f"decoy-{i}", False)
    assert lim.acquire("203.0.113.1", "u") > 0  # still locked
    assert lim.acquire("10.250.0.1", "u") > 0 and "u" in lim.accts.delay  # delay still running
    assert len(lim.users.fails) <= auth.MAX_TRACKED_USERS and len(lim.addrs.fails) <= auth.MAX_TRACKED_USERS


def test_made_up_user_ids_leave_no_per_account_state(app):
    c = TestClient(app, client=("203.0.113.9", 4000))
    for i in range(6):
        assert post(c, f"ghost-{i}", "wrong wrong wrong").status_code == 401
    lim = app.state.limiter
    assert not lim.users.fails and not lim.accts.fails and len(lim.addrs.fails) == 1


def test_forwarded_for_split_across_header_lines_is_joined_in_order(seeded_template, tmp_path, data_dir):
    a = create_app(fresh_copy(seeded_template, tmp_path / "xff.rl"), data_dir, demo_login=True,
                   trusted_proxies=["10.0.0.0/8"])
    try:
        proxy = TestClient(a, client=("10.0.0.5", 4000))

        def attempt(lines, password="wrong wrong wrong"):
            return proxy.post("/api/session", json={"user_id": "tech-rosa", "password": password},
                              headers=[("X-Forwarded-For", x) for x in lines])
        for i in range(auth.MAX_FAILS):  # spoofed first line; the proxy's own line carries the real client
            assert attempt([f"6.6.6.{i}", "203.0.113.9"]).status_code == 401
        assert attempt(["7.7.7.7", "203.0.113.9"], DEMO_PASSWORD).status_code == 429  # same client, still locked
        assert attempt(["203.0.113.9", "10.0.0.7"], DEMO_PASSWORD).status_code == 429  # trailing proxy entry skipped
        assert attempt(["6.6.6.6", "203.0.113.77"], DEMO_PASSWORD).status_code == 200  # a different client
    finally:
        a.state.store.close()


def test_known_clients_are_capped_per_user_without_touching_other_users(tmp_path, clock):
    k = auth.KnownClients(tmp_path / "known.json", clock)
    for i in range(3):
        k.add(f"192.0.2.{i}", "tech-malik")
        clock.advance(1)
    for i in range(auth.KNOWN_PER_USER + 15):  # one account signing in from many addresses
        k.add(f"10.0.{i // 250}.{i % 250 + 1}", "tech-rosa")
        clock.advance(1)
    assert len(k.data[k._keys("x", "tech-rosa")[0]]) == auth.KNOWN_PER_USER
    assert all(k.has(f"192.0.2.{i}", "tech-malik") for i in range(3))  # the other account is untouched
    assert not k.has("10.0.0.1", "tech-rosa")  # oldest of rosa's own entries went first
    last = auth.KNOWN_PER_USER + 14
    assert k.has(f"10.0.{last // 250}.{last % 250 + 1}", "tech-rosa")


def test_known_clients_drop_whole_users_least_recently_seen_first(tmp_path, clock, monkeypatch):
    monkeypatch.setattr(auth, "MAX_KNOWN_USERS", 50)
    k = auth.KnownClients(tmp_path / "known.json", clock)
    for i in range(60):
        k.add("198.51.100.4", f"user-{i}")
        clock.advance(1)
    assert len(k.data) == 50
    assert not k.has("198.51.100.4", "user-0") and k.has("198.51.100.4", "user-59")
    assert k.has("198.51.100.4", "user-10")


def _sequence(app, clock, uid, addresses):
    """Wrong guesses at the given addresses (advancing the clock a little), as (status, retry_after) pairs."""
    out = []
    for i, a in enumerate(addresses):
        r = post(TestClient(app, client=(a, 4000)), uid, "wrong wrong wrong")
        out.append((r.status_code, r.json().get("retry_after")))
        clock.advance(100 if i == 7 else 1)
    return out


def test_real_and_made_up_ids_get_identical_limiter_outcomes_from_one_address(app, clock):
    real = _sequence(app, clock, "tech-rosa", ["203.0.113.9"] * 12)
    made_up = _sequence(app, clock, "ghost-user", ["203.0.113.10"] * 12)
    assert real == made_up
    assert real[0] == (401, None) and any(c == 429 for c, _ in real)


def test_real_and_made_up_ids_get_identical_outcomes_across_addresses(app, clock):
    def addrs(base):
        return [f"{base}.{i}" for i in range(1, 19)]
    real = _sequence(app, clock, "tech-rosa", addrs("10.20.0"))
    clock.advance(auth.ACCT_WINDOW + 1)
    made_up = _sequence(app, clock, "ghost-user", addrs("10.21.0"))
    assert real == made_up
    assert any(c == 429 and 0 < r <= auth.ACCT_DELAY_CAP for c, r in real)  # the account-wide delay shows for both


def test_fake_id_flood_cannot_evict_a_real_accounts_state_in_the_ghost_maps(clock):
    lim = auth.LoginLimiter(clock)
    for _ in range(auth.MAX_FAILS):
        lim.acquire("203.0.113.1", "tech-rosa")
        lim.release("203.0.113.1", "tech-rosa", False)
    for i in range(auth.MAX_TRACKED_USERS + 100):
        a = f"172.16.{i // 250}.{i % 250 + 1}"
        lim.acquire(a, f"ghost-{i}", exists=False)
        lim.release(a, f"ghost-{i}", False, exists=False)
    assert lim.acquire("203.0.113.1", "tech-rosa") > 0
    assert len(lim.ghost_users.fails) <= auth.MAX_TRACKED_USERS
