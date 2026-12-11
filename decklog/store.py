"""Relate store owner.

The Relate Python connection is thread-affine, so every query in the app is
routed through one owning thread that holds the single writing connection.
Callers hand over a function; it runs on the owner thread and the result (or
exception) comes back through a Future. Nothing else opens the .rl file.
"""
from __future__ import annotations

import queue
import threading
from concurrent.futures import Future

import relate


class Tx:
    """Query helper bound to the owning thread's connection."""

    def __init__(self, conn):
        self._conn = conn

    def q(self, cypher: str, **params) -> list[dict]:
        rows = self._conn.execute(cypher, params or None).fetchall()
        return [r.data() for r in rows]

    def one(self, cypher: str, **params) -> dict | None:
        rows = self.q(cypher, **params)
        return rows[0] if rows else None


class Store:
    def __init__(self, path: str, read_only: bool = False):
        self.path = str(path)
        self._jobs: queue.Queue = queue.Queue()
        self._ready: Future = Future()
        self._thread = threading.Thread(
            target=self._run, args=(read_only,), name="relate-owner", daemon=True
        )
        self._thread.start()
        self._ready.result()

    def _run(self, read_only: bool) -> None:
        try:
            conn = relate.connect(self.path, read_only=True) if read_only else relate.connect(self.path)
        except BaseException as exc:  # surface open failures to the caller
            self._ready.set_exception(exc)
            return
        self._ready.set_result(True)
        while True:
            job = self._jobs.get()
            if job is None:
                break
            fn, write, fut = job
            try:
                if write:
                    conn.autocommit = False
                    try:
                        result = fn(Tx(conn))
                        conn.commit()
                    except BaseException:
                        conn.rollback()
                        raise
                    finally:
                        conn.autocommit = True
                else:
                    result = fn(Tx(conn))
                fut.set_result(result)
            except BaseException as exc:
                fut.set_exception(exc)
        conn.close()

    def _submit(self, fn, write: bool):
        fut: Future = Future()
        self._jobs.put((fn, write, fut))
        return fut.result()

    def read(self, fn):
        """Run fn(tx) on the owner thread without an explicit transaction."""
        return self._submit(fn, False)

    def write(self, fn):
        """Run fn(tx) as one transaction: commit on return, roll back on error."""
        return self._submit(fn, True)

    def q(self, cypher: str, **params) -> list[dict]:
        return self.read(lambda tx: tx.q(cypher, **params))

    def close(self) -> None:
        if self._thread.is_alive():
            self._jobs.put(None)
            self._thread.join()
