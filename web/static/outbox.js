/*
I built DeckLog Relate as a solo project during the Relate by Neo4j Hackathon. The idea of capturing field notes offline and turning them into searchable, cited briefs, along with the local-first outbox pattern, came from my earlier personal note-taking idea. I designed and built the entire application for this hackathon, including the Relate graph model, Python/FastAPI backend, IndexedDB offline outbox, Switchboard UI, fixtures, and tests.

I directed the architecture and interface design. Anthropic Claude helped me write most of the code, synthetic fixtures, and documentation. I used OpenAI ImageGen for a visual design reference. OpenAI Codex helped me implement the Switchboard interface, harden offline capture and reviewer drafts, verify the build, and edit the demo. I recorded the demo in my app with synthetic data, exported its PDF, and used HeyGen Creative Studio to narrate it with a clone of my own voice. The running app has no runtime AI dependency. I use typed transcripts for voice notes.
*/

// Durable field outbox in IndexedDB.
//
// Local first: every visit, capture and wrap-up is written to IndexedDB, together
// with the operation that will send it, before any network attempt, so nothing is
// lost when the connection drops or the tab reloads.
// Flush: queued operations go oldest first, one at a time. A failing item is
// marked and retried later without blocking unrelated items, and an item left
// "uploading" by an interrupted flush resumes as pending. Stable client IDs make
// every retry idempotent on the server.
// Ownership: each record is keyed by workspace and technician, so one person's
// queue is never sent under another account.
// Ordering: a visit is sent before its captures, and captures before the wrap-up.
// Identity changes: a flush stops as soon as the signed-in account changes, and a
// server "identity_changed" reply leaves the item queued for its real owner.

const DB_NAME = "decklog-relate";
const DB_VERSION = 1;
const STORES = ["ops", "visits", "captures", "briefs", "cache"];
let dbp;

function db() {
  dbp ??= new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const d = req.result;
      for (const s of STORES) {
        if (!d.objectStoreNames.contains(s)) {
          const os = d.createObjectStore(s, { keyPath: s === "briefs" || s === "cache" ? "key" : "id" });
          os.createIndex("owner", "owner");
        }
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
  return dbp;
}

function wrap(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

export async function put(store, value) {
  const d = await db();
  const tx = d.transaction(store, "readwrite");
  tx.objectStore(store).put(value);
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve(value);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error);
  });
}

export async function get(store, key) {
  const d = await db();
  return wrap(d.transaction(store).objectStore(store).get(key));
}

export async function del(store, key) {
  const d = await db();
  const tx = d.transaction(store, "readwrite");
  tx.objectStore(store).delete(key);
  return new Promise((resolve) => { tx.oncomplete = resolve; });
}

export async function byOwner(store, owner) {
  const d = await db();
  return wrap(d.transaction(store).objectStore(store).index("owner").getAll(owner));
}

export async function all(store) {
  const d = await db();
  return wrap(d.transaction(store).objectStore(store).getAll());
}

export function ownerKey(me) {
  return `${me.ws}:${me.id}`;
}

export function newId(prefix) {
  const r = crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2);
  return `${prefix}-${r}`;
}

let seq = 0;
function newOperation(me, op) {
  return {
    id: newId("op"),
    owner: ownerKey(me),
    userId: me.id,
    createdAt: new Date().toISOString(),
    seq: Date.now() * 1000 + (seq++ % 1000),
    status: "pending",
    attempts: 0,
    lastError: "",
    ...op,
  };
}

export function enqueue(me, op) {
  return put("ops", newOperation(me, op));
}

// All work inside stage must be synchronous or await only requests on this transaction.
async function writeCaptureBatch(stage) {
  const d = await db();
  const tx = d.transaction(["captures", "ops"], "readwrite");
  const committed = new Promise((resolve, reject) => {
    tx.oncomplete = resolve;
    tx.onabort = () => reject(tx.error || new DOMException("Device save interrupted", "AbortError"));
  });
  try {
    await stage(tx.objectStore("captures"), tx.objectStore("ops"));
  } catch (error) {
    // A synchronous staging error must roll back earlier successful requests too.
    try { tx.abort(); } catch { /* a failed request can already have aborted it */ }
    await committed.catch(() => {});
    throw error;
  }
  await committed;
}

export function saveCapture(me, capture, remote) {
  if (!me || ownerKey(me) !== capture.owner || capture.owner !== activeOwner) {
    throw new Error("The account for this visit changed. Reopen it under its owner.");
  }
  const op = newOperation(me, { kind: "capture", visitId: capture.visitId, captureId: capture.id, remote });
  return writeCaptureBatch((captures, ops) => {
    captures.add(capture);
    ops.add(op);
  });
}

// Older clients could save the capture and then fail to create its send operation.
// Only load blobs for missing operations. Overlapping tabs serialize on this transaction.
async function recoverCaptures(me) {
  const owner = ownerKey(me);
  if (capturesChecked || owner !== activeOwner) return;
  await writeCaptureBatch(async (captures, ops) => {
    const [ids, operations] = await Promise.all([
      wrap(captures.index("owner").getAllKeys(owner)), wrap(ops.index("owner").getAll(owner)),
    ]);
    const tracked = new Set(operations.filter(o => o.kind === "capture").map(o => o.captureId));
    const parents = new Set(operations.filter(o => o.kind === "visit").map(o => o.visitId));
    const missing = await Promise.all(ids.filter(id => !tracked.has(id)).map(id => wrap(captures.get(id))));
    for (const capture of missing) {
      const op = newOperation(me, { kind: "capture", captureId: capture.id, visitId: capture.visitId,
        remote: !parents.has(capture.visitId) });
      // Keep an older queued wrap-up or media deletion behind its recovered capture.
      for (const other of operations) {
        if (other.status !== "sent" && isBehind(op, other)) op.seq = Math.min(op.seq, other.seq - 0.5);
      }
      ops.add(op);
    }
  });
  if (owner === activeOwner) capturesChecked = true;
}

// ---------------------------------------------------------------- flush ----
let flushing = false;
let activeOwner = null;
let capturesChecked = false;
const listeners = new Set();

export function onChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
function notify() {
  listeners.forEach((fn) => fn());
}

export async function setActive(me) {
  activeOwner = me ? ownerKey(me) : null;
  capturesChecked = false;
  if (me) await recoverCaptures(me);
}

export async function state(me) {
  if (!me) return { pending: 0, blocked: 0, sent: 0, items: [] };
  const items = (await byOwner("ops", ownerKey(me))).sort((a, b) => a.seq - b.seq);
  // behind[opId] = unsent items that cannot go out until that blocked op is retried or discarded
  const behind = {};
  for (const b of items) if (b.status === "blocked") behind[b.id] = items.filter((o) => isBehind(b, o) && (o.status === "pending" || o.status === "uploading")).length;
  return {
    items,
    behind,
    pending: items.filter((i) => i.status === "pending" || i.status === "uploading").length,
    blocked: items.filter((i) => i.status === "blocked").length,
    sent: items.filter((i) => i.status === "sent").length,
    flushing,
  };
}

// Is `o` stuck behind blocked op `b`? (visit blocks all of its visit's ops; a capture blocks the wrap-up and its media delete)
function isBehind(b, o) {
  if (o.id === b.id) return false;
  if (b.kind === "visit") return o.visitId === b.visitId;
  if (b.kind === "capture") return (o.kind === "wrapup" && o.visitId === b.visitId) || (o.kind === "media-delete" && o.captureId === b.captureId);
  return false;
}

// send(op) performs the HTTP call and throws {status, code} on failure.
export async function flush(me, send) {
  const owner = ownerKey(me);
  if (flushing || activeOwner !== owner) return { skipped: true };
  flushing = true;
  notify();
  const result = { sent: 0, failed: 0, waiting: 0, stopped: null };
  try {
    await recoverCaptures(me);
    const ops = (await byOwner("ops", owner)).sort((a, b) => a.seq - b.seq);
    for (const op of ops) if (op.status === "uploading") op.status = "pending"; // resumed after a crash
    const sentVisits = new Set(ops.filter((o) => o.kind === "visit" && o.status === "sent").map((o) => o.visitId));
    const unsentCaptures = (vid) => ops.some((o) => o.kind === "capture" && o.visitId === vid && o.status !== "sent");
    for (const op of ops) {
      if (activeOwner !== owner) { result.stopped = "account_changed"; break; }
      if (op.status !== "pending") continue;
      // Parent visit first, then its captures, then the wrap-up/end event.
      // (an op marked `remote` belongs to a visit that already lives on the server, e.g. one opened from another device)
      if (op.kind !== "visit" && !op.remote && !sentVisits.has(op.visitId)) { result.waiting++; continue; }
      if (op.kind === "wrapup" && unsentCaptures(op.visitId)) { result.waiting++; continue; }
      if (op.kind === "media-delete" && ops.some((o) => o.kind === "capture" && o.captureId === op.captureId && o.status !== "sent")) { result.waiting++; continue; }
      op.status = "uploading";
      await put("ops", op);
      notify();
      try {
        await send(op);
        op.status = "sent";
        op.sentAt = new Date().toISOString();
        op.lastError = "";
        await put("ops", op); // record success before anything else
        if (op.kind === "visit") sentVisits.add(op.visitId);
        result.sent++;
      } catch (e) {
        op.attempts += 1;
        op.lastError = e.code || e.message || String(e);
        const retryable = !e.status || e.status >= 500 || e.status === 401 || e.status === 408 || e.status === 425 || e.status === 429 ||
          (e.status === 409 && (e.code === "visit_not_synced" || e.code === "identity_changed"));
        op.status = retryable ? "pending" : "blocked";
        await put("ops", op);
        result.failed++;
        if (e.code === "identity_changed" || e.status === 401) { result.stopped = e.code || "signed_out"; break; }
        // otherwise fall through: no head-of-line blocking
      }
      notify();
    }
  } finally {
    flushing = false;
    notify();
  }
  return result;
}

export async function retryBlocked(me) {
  for (const op of await byOwner("ops", ownerKey(me))) {
    if (op.status === "blocked") {
      op.status = "pending";
      await put("ops", op);
    }
  }
  notify();
}

export async function retry(me, opId) {
  const op = await get("ops", opId);
  if (op && op.owner === ownerKey(me) && op.status === "blocked") { op.status = "pending"; await put("ops", op); }
  notify();
}

// ------------------------------------------------------------- discard ----
// What discarding a blocked op removes from this device: the op, plus ops that can never
// be sent without it (a visit: its captures, wrap-up and media deletes; a capture: its
// media delete), plus the matching local visit/capture/blob records.
async function plan(me, opId) {
  const owner = ownerKey(me);
  const op = await get("ops", opId);
  if (!op || op.owner !== owner || op.status !== "blocked") return null;
  const ops = await byOwner("ops", owner);
  const drop = [op];
  let captures = [], visit = null, strip = [];
  if (op.kind === "visit") {
    drop.push(...ops.filter((o) => o.id !== op.id && o.visitId === op.visitId));
    captures = (await byOwner("captures", owner)).filter((c) => c.visitId === op.visitId);
    visit = await get("visits", op.visitId);
  } else if (op.kind === "capture") {
    drop.push(...ops.filter((o) => o.id !== op.id && o.kind === "media-delete" && o.captureId === op.captureId));
    const c = await get("captures", op.captureId);
    if (c && c.owner === owner) captures = [c];
    strip = ops.filter((o) => o.kind === "wrapup" && o.visitId === op.visitId && o.status !== "sent");
  } else if (op.kind === "wrapup") {
    visit = await get("visits", op.visitId);
  }
  return { op, drop, captures, visit, strip };
}

// Summary for the confirmation dialog (nothing is changed).
export async function impact(me, opId) {
  const p = await plan(me, opId);
  if (!p) return null;
  return { kind: p.op.kind, ops: p.drop.length, captures: p.captures.length, files: p.captures.filter((c) => c.blob).length,
    wrapups: p.drop.filter((o) => o.kind === "wrapup").length, captureKind: p.captures[0]?.kind || "" };
}

// Remove a whole visit from this device (visit record, captures with their files, queued ops).
export async function removeVisit(me, vid) {
  const owner = ownerKey(me);
  const v = await get("visits", vid);
  if (v && v.owner === owner) await del("visits", vid);
  for (const c of await byOwner("captures", owner)) if (c.visitId === vid) await del("captures", c.id);
  for (const o of await byOwner("ops", owner)) if (o.visitId === vid) await del("ops", o.id);
  notify();
}

export async function discard(me, opId) {
  const p = await plan(me, opId);
  if (!p) return null;
  if (p.op.kind === "visit") { if (p.visit) await del("visits", p.visit.id); }
  else if (p.op.kind === "wrapup") { if (p.visit && p.visit.owner === ownerKey(me)) { p.visit.status = "open"; await put("visits", p.visit); } }
  for (const c of p.captures) await del("captures", c.id);
  for (const w of p.strip) { // an unsent wrap-up must not reference a capture that no longer exists
    w.payload = { ...w.payload, items: (w.payload?.items || []).filter((i) => i.capture_id !== p.op.captureId) };
    await put("ops", w);
  }
  for (const o of p.drop) await del("ops", o.id);
  notify();
  return { ops: p.drop.length, captures: p.captures.length };
}
