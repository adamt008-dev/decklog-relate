"""Sign-in: scrypt password hashes, a per-user failure limiter and hashed server-side sessions.

Standard library only. Files (all under the data dir):
  credentials.json  {user_id: {"salt": hex, "hash": hex}}   never holds a plaintext password
  sessions.json     {sha256(token): {"uid": str, "exp": epoch seconds}}

Both stores re-read their file when it changes on disk, so the operator CLI
(`python -m decklog.cli set-password`) takes effect in a running server.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import math
import os
import secrets
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Callable

SCRYPT = dict(n=2**14, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
SALT_BYTES = 16
MIN_PASSWORD = 10
MAX_PASSWORD = 1024            # longer attempts are refused without hashing the whole thing
MAX_FAILS, FAIL_WINDOW, LOCK_SECONDS = 5, 300, 300
ADDR_MAX_FAILS = 20            # failures from one client address, across all user ids
ACCT_THRESHOLD, ACCT_WINDOW = 10, 900   # failures for one account from any address that start the throttle
KNOWN_TTL, KNOWN_PER_USER, MAX_KNOWN_USERS = 30 * 24 * 3600, 20, 2000  # signed-in (address, user) pairs exempt from the account delay
ACCT_DELAY_FIRST, ACCT_DELAY_CAP = 2, 30  # throttle: 2 s between attempts, doubling to 30 s
BUSY_RETRY = 2                 # seconds to wait when only in-flight attempts are filling the allowance
SESSION_TTL = 14 * 24 * 3600
MAX_SESSIONS = 500
MAX_TRACKED_USERS = 10_000
_DUMMY_SALT = bytes(SALT_BYTES)


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)


def _sig(path: Path):
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def _atomic_write(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Credentials:
    """Password store. Unknown users and users without a credential cost the same time as a wrong password."""

    def __init__(self, path: Path):
        self.path, self.lock = Path(path), threading.Lock()
        self._seen = None
        self.data: dict[str, dict] = {}
        self._reload()

    def _reload(self) -> None:
        sig = _sig(self.path)
        if sig == self._seen:
            return
        raw = _load_json(self.path) if sig else None
        self.data = {u: {"salt": v["salt"], "hash": v["hash"]} for u, v in raw.items()
                     if isinstance(v, dict) and isinstance(v.get("salt"), str) and isinstance(v.get("hash"), str)
                     } if isinstance(raw, dict) else {}
        self._seen = sig

    def exists(self) -> bool:
        return self.path.exists()

    def has(self, uid: str) -> bool:
        with self.lock:
            self._reload()
            return uid in self.data

    def set_password(self, uid: str, password: str) -> None:
        if not isinstance(password, str) or len(password) < MIN_PASSWORD:
            raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
        self.set_many([uid], password)

    def set_many(self, uids, password: str) -> None:
        """Give each user the same password (fresh random salt per user)."""
        if not isinstance(password, str) or not password or len(password) > MAX_PASSWORD:
            raise ValueError("bad password")
        with self.lock:
            self._reload()
            for uid in uids:
                salt = secrets.token_bytes(SALT_BYTES)
                self.data[uid] = {"salt": salt.hex(), "hash": _hash(password, salt).hex()}
            _atomic_write(self.path, self.data)
            self._seen = _sig(self.path)

    def verify(self, uid: str, password) -> bool:
        with self.lock:
            self._reload()
            rec = self.data.get(uid) if isinstance(uid, str) else None
        try:
            salt = bytes.fromhex(rec["salt"]) if rec else _DUMMY_SALT
            want = bytes.fromhex(rec["hash"]) if rec else bytes(SCRYPT["dklen"])
        except ValueError:
            rec, salt, want = None, _DUMMY_SALT, bytes(SCRYPT["dklen"])
        pw_ok = isinstance(password, str) and len(password) <= MAX_PASSWORD
        got = _hash(password if pw_ok else "", salt)          # same work on every path
        return hmac.compare_digest(got, want) and rec is not None and pw_ok


class _Bucket:
    """Failure counts, in-flight attempts and locks for one kind of key, all guarded by the limiter's lock."""

    def __init__(self, limit: int, protect: bool = True):
        self.limit, self.protect = limit, protect  # protect=False: any entry may be evicted (made-up user ids)
        self.fails: OrderedDict[str, list[float]] = OrderedDict()
        self.locked: dict[str, float] = {}
        self.inflight: dict[str, int] = {}

    def check(self, k: str, now: float) -> int:
        """0 when an attempt may start; otherwise the seconds to wait."""
        until = self.locked.get(k)
        if until is not None:
            if until > now:
                return max(1, math.ceil(until - now))
            del self.locked[k]
        recent = [t for t in self.fails.get(k, []) if now - t < FAIL_WINDOW]
        if recent:
            self.fails[k] = recent
        else:
            self.fails.pop(k, None)
        if len(recent) + self.inflight.get(k, 0) >= self.limit:
            return BUSY_RETRY  # the attempts already running could use up the allowance
        return 0

    def reserve(self, k: str) -> None:
        self.inflight[k] = self.inflight.get(k, 0) + 1

    def release(self, k: str) -> None:
        n = self.inflight.get(k, 0) - 1
        if n > 0:
            self.inflight[k] = n
        else:
            self.inflight.pop(k, None)

    def fail(self, k: str, now: float) -> None:
        hits = [t for t in self.fails.get(k, []) if now - t < FAIL_WINDOW] + [now]
        if len(hits) >= self.limit:
            self.locked[k] = now + LOCK_SECONDS
            self.fails.pop(k, None)
        else:
            self.fails[k] = hits
            self.fails.move_to_end(k)
        if len(self.fails) > MAX_TRACKED_USERS:  # oldest first, never an entry that is locked or has attempts running
            for k2 in list(self.fails):
                if len(self.fails) <= MAX_TRACKED_USERS:
                    break
                if not self.protect or (self.locked.get(k2, 0) <= now and not self.inflight.get(k2)):
                    del self.fails[k2]
        if len(self.locked) > MAX_TRACKED_USERS:
            for u in [u for u, t in sorted(self.locked.items(), key=lambda kv: kv[1])
                      if t <= now or not self.protect]:
                if len(self.locked) <= MAX_TRACKED_USERS:
                    break
                del self.locked[u]


class _AccountThrottle:
    """Per user id, across every address: after ACCT_THRESHOLD failures in ACCT_WINDOW seconds, attempts must be
    spaced by a delay that doubles from ACCT_DELAY_FIRST to ACCT_DELAY_CAP. It slows distributed guessing
    but never locks the account for minutes, so a stranger cannot shut the real user out."""

    def __init__(self, protect: bool = True):
        self.protect = protect  # protect=False: any entry may be evicted (made-up user ids)
        self.fails: OrderedDict[str, list[float]] = OrderedDict()
        self.inflight: dict[str, int] = {}
        self.delay: dict[str, int] = {}
        self.next_ok: dict[str, float] = {}

    def _over(self, k: str, now: float) -> bool:
        recent = [t for t in self.fails.get(k, []) if now - t < ACCT_WINDOW]
        if recent:
            self.fails[k] = recent
        else:
            self.fails.pop(k, None)
        return len(recent) + self.inflight.get(k, 0) >= ACCT_THRESHOLD

    def check(self, k: str, now: float) -> int:
        if not self._over(k, now):
            self.delay.pop(k, None)
            self.next_ok.pop(k, None)
            return 0
        wait = self.next_ok.get(k, 0) - now
        return max(1, math.ceil(wait)) if wait > 0 else 0

    def reserve(self, k: str, now: float, bump: bool = True) -> None:
        if bump and self._over(k, now):  # an attempt allowed while throttled sets the delay before the next one
            d = self.delay.get(k)
            d = ACCT_DELAY_FIRST if d is None else min(d * 2, ACCT_DELAY_CAP)
            self.delay[k], self.next_ok[k] = d, now + d
        self.inflight[k] = self.inflight.get(k, 0) + 1

    def release(self, k: str) -> None:
        n = self.inflight.get(k, 0) - 1
        if n > 0:
            self.inflight[k] = n
        else:
            self.inflight.pop(k, None)

    def fail(self, k: str, now: float) -> None:
        self.fails[k] = [t for t in self.fails.get(k, []) if now - t < ACCT_WINDOW] + [now]
        self.fails.move_to_end(k)
        if len(self.fails) > MAX_TRACKED_USERS:  # oldest first, never an account that has a delay running
            for k2 in list(self.fails):
                if len(self.fails) <= MAX_TRACKED_USERS:
                    break
                if not self.protect or (k2 not in self.delay and not self.inflight.get(k2)):
                    del self.fails[k2]
                    self.delay.pop(k2, None)
                    self.next_ok.pop(k2, None)

    def clear(self, k: str) -> None:
        self.fails.pop(k, None)
        self.delay.pop(k, None)
        self.next_ok.pop(k, None)


def bucket_address(addr) -> str:
    """Limiter key for a client address: IPv6 collapses to its /64 prefix; IPv4 and anything else is unchanged."""
    text = str(addr)[:64]
    try:
        ip = ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return text
    mapped = getattr(ip, "ipv4_mapped", None)
    if ip.version == 6 and not mapped:
        return f"{ipaddress.ip_network((ip, 64), strict=False).network_address}/64"
    return str(mapped or ip)


class ConfigError(ValueError):
    """Bad server setting (for example an unparsable trusted-proxy entry)."""


def parse_trusted_proxies(spec) -> list:
    """Comma-separated IPs/CIDRs (a string, or a list of such strings) -> list of ip_network."""
    parts = [x.strip() for chunk in ([spec] if isinstance(spec, str) else spec or []) for x in chunk.split(",")]
    out = []
    for x in filter(None, parts):
        try:
            out.append(ipaddress.ip_network(x, strict=False))
        except ValueError:
            raise ConfigError(f"bad trusted proxy address: {x!r}") from None
    return out


def _in(addr: str, nets) -> bool:
    try:
        ip = ipaddress.ip_address(str(addr).strip().split("%", 1)[0])
    except ValueError:
        return False
    return any(ip in n for n in nets if n.version == ip.version)


def is_trusted_peer(peer, nets) -> bool:
    return bool(nets) and peer is not None and _in(peer, nets)


def client_address(peer, forwarded_for, nets) -> str:
    """The client address to rate-limit. X-Forwarded-For counts only when the socket peer is a trusted proxy;
    then the right-most entry that is not itself a trusted proxy wins, so a spoofed left-most entry cannot."""
    peer = peer or "unknown"
    if not forwarded_for or not is_trusted_peer(peer, nets):
        return peer
    for entry in reversed([e.strip() for e in forwarded_for.split(",")]):
        if _in(entry, nets):
            continue
        try:
            ipaddress.ip_address(entry.split("%", 1)[0])
        except ValueError:
            return peer
        return entry
    return peer


class KnownClients:
    """Client buckets that signed in as a user within KNOWN_TTL, persisted so the real user is not slowed by the
    account-wide delay. Shape {sha256(user id): {sha256(client bucket): last sign-in}}: hashes and times, no secret.
    Each user keeps its KNOWN_PER_USER most recent buckets, evicted only among that user's own entries; only when
    more than MAX_KNOWN_USERS users are recorded are whole users dropped, least recently seen first."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path, self.clock, self.lock = Path(path), clock, threading.Lock()
        raw = _load_json(self.path) if self.path.exists() else None
        self.data: dict[str, dict[str, float]] = {}
        if isinstance(raw, dict):  # an older flat file (key -> time) has no dict values and is dropped
            for u, entry in raw.items():
                if isinstance(u, str) and isinstance(entry, dict):
                    self.data[u] = {c: float(t) for c, t in entry.items() if isinstance(c, str) and isinstance(t, (int, float))}

    @staticmethod
    def _keys(addr, uid) -> tuple[str, str]:
        sha = lambda x: hashlib.sha256(x.encode("utf-8")).hexdigest()  # noqa: E731
        return sha(str(uid)[:128]), sha(bucket_address(addr))

    def has(self, addr, uid) -> bool:
        u, c = self._keys(addr, uid)
        with self.lock:
            ts = self.data.get(u, {}).get(c)
        return ts is not None and 0 <= self.clock() - ts < KNOWN_TTL

    def add(self, addr, uid) -> None:
        u, c = self._keys(addr, uid)
        with self.lock:
            now = self.clock()
            entry = {k: t for k, t in self.data.get(u, {}).items() if 0 <= now - t < KNOWN_TTL}
            entry[c] = now
            if len(entry) > KNOWN_PER_USER:
                entry = dict(sorted(entry.items(), key=lambda kv: kv[1])[-KNOWN_PER_USER:])
            self.data[u] = entry
            if len(self.data) > MAX_KNOWN_USERS:
                self.data = {k: e for k, e in self.data.items() if e and now - max(e.values()) < KNOWN_TTL}
            if len(self.data) > MAX_KNOWN_USERS:
                keep = sorted(self.data, key=lambda k: max(self.data[k].values()))[-MAX_KNOWN_USERS:]
                self.data = {k: self.data[k] for k in keep}
            _atomic_write(self.path, self.data)


class LoginLimiter:
    """Brute-force limits, in memory. acquire() counts failures and attempts still in flight under one lock,
    so concurrent guesses cannot all slip past the check; release() settles the slot.

    * (address, user id): MAX_FAILS failures in FAIL_WINDOW seconds lock that pair for LOCK_SECONDS, so a stranger
      cannot lock the real user out from another address.
    * address, across user ids: ADDR_MAX_FAILS failures lock that address (password spraying).
    * user id, across addresses: ACCT_THRESHOLD failures in ACCT_WINDOW start a short progressive delay (no lock).
    IPv6 addresses are bucketed by /64.
    """

    def __init__(self, clock: Callable[[], float] = time.time, known: KnownClients | None = None):
        self.clock, self.lock, self.known = clock, threading.Lock(), known
        self.users, self.addrs, self.accts = _Bucket(MAX_FAILS), _Bucket(ADDR_MAX_FAILS), _AccountThrottle()
        # Made-up user ids get the same rules (so 401/429/retry_after reveal nothing about which ids exist), but in
        # separate maps that may be evicted freely, so a flood of fake ids can never push out a real account's state.
        self.ghost_users, self.ghost_accts = _Bucket(MAX_FAILS, protect=False), _AccountThrottle(protect=False)

    @staticmethod
    def _keys(addr, uid) -> tuple[str, str, str]:
        a, u = bucket_address(addr), str(uid)[:128]
        return f"{a}|{u}", a, u

    def acquire(self, addr, uid, exists: bool = True) -> int:
        """Reserve an attempt slot and return 0, or return the seconds to wait (nothing reserved).

        `exists` says the user id is a real account; made-up ids follow the same rules in evictable maps."""
        ku, ka, kc = self._keys(addr, uid)
        users, accts = (self.users, self.accts) if exists else (self.ghost_users, self.ghost_accts)
        with self.lock:
            now = self.clock()
            exempt = exists and self.known is not None and self.known.has(addr, uid)  # real user, usual address
            wait = max(self.addrs.check(ka, now), users.check(ku, now), 0 if exempt else accts.check(kc, now))
            if wait:
                return wait
            self.addrs.reserve(ka)
            users.reserve(ku)
            accts.reserve(kc, now, bump=not exempt)
            return 0

    def release(self, addr, uid, ok: bool, exists: bool = True) -> None:
        """Settle a slot taken by acquire(): a success clears that user's failures; a failure is recorded."""
        ku, ka, kc = self._keys(addr, uid)
        users, accts = (self.users, self.accts) if exists else (self.ghost_users, self.ghost_accts)
        with self.lock:
            now = self.clock()
            self.addrs.release(ka)
            users.release(ku)
            accts.release(kc)
            if ok:
                users.fails.pop(ku, None)
                accts.clear(kc)
            else:
                self.addrs.fail(ka, now)
                users.fail(ku, now)
                accts.fail(kc, now)


class Sessions:
    """Opaque session tokens. Only sha256(token) is stored, with an expiry enforced on every read."""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path, self.clock, self.lock = Path(path), clock, threading.Lock()
        self._seen = None
        self.data: dict[str, dict] = {}
        self._reload()

    @staticmethod
    def _digest(tok: str) -> str:
        return hashlib.sha256(tok.encode("utf-8")).hexdigest()

    def _reload(self) -> None:
        sig = _sig(self.path)
        if sig == self._seen:
            return
        raw = _load_json(self.path) if sig else None
        # An old-format file maps token -> uid string; those entries are not dicts and are discarded.
        self.data = {k: {"uid": v["uid"], "exp": float(v["exp"])} for k, v in raw.items()
                     if isinstance(v, dict) and isinstance(v.get("uid"), str)
                     and isinstance(v.get("exp"), (int, float))} if isinstance(raw, dict) else {}
        self._seen = sig

    def _save(self) -> None:
        _atomic_write(self.path, self.data)
        self._seen = _sig(self.path)

    def issue(self, uid: str) -> str:
        with self.lock:
            self._reload()
            now = self.clock()
            self.data = {k: v for k, v in self.data.items() if v["exp"] > now}
            tok = secrets.token_urlsafe(32)
            self.data[self._digest(tok)] = {"uid": uid, "exp": now + SESSION_TTL}
            if len(self.data) > MAX_SESSIONS:
                keep = sorted(self.data.items(), key=lambda kv: kv[1]["exp"])[-MAX_SESSIONS:]
                self.data = dict(keep)
            self._save()
            return tok

    def get(self, tok: str | None) -> str | None:
        if not tok:
            return None
        with self.lock:
            self._reload()
            rec = self.data.get(self._digest(tok))
            if not rec:
                return None
            if rec["exp"] <= self.clock():
                del self.data[self._digest(tok)]
                self._save()
                return None
            return rec["uid"]

    def drop(self, tok: str | None) -> None:
        if not tok:
            return
        with self.lock:
            self._reload()
            if self.data.pop(self._digest(tok), None):
                self._save()

    def revoke_user(self, uid: str) -> int:
        with self.lock:
            self._reload()
            gone = [k for k, v in self.data.items() if v["uid"] == uid]
            for k in gone:
                del self.data[k]
            if gone:
                self._save()
            return len(gone)


class DemoCredentialsInUse(RuntimeError):
    """credentials.json (the non-demo store) accepts the published demo password."""


def check_no_demo_password(creds_path: Path, demo_pw: str) -> None:
    """Refuse to run outside demo mode with any credential that verifies against the shipped demo password."""
    creds = Credentials(creds_path)
    bad = [uid for uid in list(creds.data) if creds.verify(uid, demo_pw)]
    if bad:
        raise DemoCredentialsInUse(
            f"{creds_path} accepts the published demo password for: {', '.join(sorted(bad))}. "
            "Delete that file, or set new passwords with: python -m decklog.cli set-password <user_id>")


def demo_password(path: Path) -> str:
    return json.loads(Path(path).read_text(encoding="utf-8"))["password"]


def set_password_and_revoke(data_dir: Path, uid: str, password: str) -> int:
    """Operator path: set a user's password and sign that user out everywhere. Returns sessions revoked."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    Credentials(data_dir / "credentials.json").set_password(uid, password)
    return Sessions(data_dir / "sessions.json").revoke_user(uid)
