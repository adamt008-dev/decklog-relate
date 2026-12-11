// DeckLog Relate client: plain ES modules, no build step.
import * as box from "./outbox.js";

const $main = document.getElementById("main");
const $net = document.getElementById("net");
const $who = document.getElementById("who");
const $chip = document.getElementById("outbox-chip");
const $banner = document.getElementById("banner");

// This app uses the URL fragment for routes. A skip link must only move focus.
document.querySelector(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  $main.focus({ preventScroll: true });
  $main.scrollIntoView({ block: "start" });
});

$main.addEventListener("click", (event) => {
  const key = event.target.closest("[data-jump]");
  if (!key) return;
  const target = document.getElementById(key.dataset.jump);
  if (!target) return;
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "start" });
});

let keyboardFocus = true;
window.addEventListener("keydown", (event) => {
  if (event.isTrusted) keyboardFocus = true;
}, { capture: true });
window.addEventListener("pointerdown", (event) => {
  if (event.isTrusted) keyboardFocus = false;
}, { capture: true });

$main.addEventListener("focusin", (event) => {
  const panel = event.target.closest(".capture-panel, .wcap, .brief-local, .brief-related");
  if (!panel) return;
  const key = $main.querySelector(`[data-jump="${panel.id}"]`);
  if (!key) return;
  key.parentElement.querySelectorAll("[data-jump]").forEach((other) => {
    other.setAttribute("aria-pressed", String(other === key));
  });

  const control = event.target;
  if (keyboardFocus && control !== panel && panel.classList.contains("capture-panel")) {
    requestAnimationFrame(() => revealCaptureControl(control));
  }
});

function revealCaptureControl(control) {
  // A pointer press must keep its target in place until the click completes.
  if (!keyboardFocus || document.activeElement !== control) return;
  const dock = $main.querySelector(".capture-keys");
  if (!dock) return;
  const style = getComputedStyle(dock);
  if (style.position !== "sticky" || style.bottom === "auto") return;
  const bounds = control.getBoundingClientRect();
  const keys = dock.getBoundingClientRect();
  const overlap = bounds.bottom - keys.top;
  if (overlap <= 0 || bounds.top >= keys.bottom || bounds.left >= keys.right || bounds.right <= keys.left) return;
  // Leave enough space above the keys for the control's focus ring.
  window.scrollBy({ top: Math.ceil(overlap) + 8, behavior: "instant" });
}

let me = null;           // {id, name, role, ws, workspace}
let offlineIdentity = false;

// ------------------------------------------------------------------ util ---
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const h = (strings, ...vals) => strings.reduce((a, s, i) => a + s + (i < vals.length ? vals[i] : ""), "");
// Long ids (visit and source UUIDs) show their first 8 characters; the full value stays in the title.
const short = (id) => { id = String(id ?? ""); return id.length > 12 ? id.slice(0, 8) + "…" : id; };
const idTag = (id) => `<span class="idtag" title="${esc(id)}">${esc(short(id))}</span>`;
const icon = (name) => `<svg class="icon" aria-hidden="true" focusable="false"><use href="/static/switchboard.svg#${name}"></use></svg>`;
const captureIcon = { note: "note", photo: "photo", voice: "mic" };
const jumpKey = (id, label, selected = false, glyph = "") => h`<button type="button" class="jump-key"
  data-jump="${id}" aria-controls="${id}" aria-pressed="${selected}">${glyph ? icon(glyph) : ""}<span>${label}</span></button>`;
const fmtTime = (iso) => (iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");
let dismissToast;
function toast(msg) {
  dismissToast?.();
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = msg;
  let notice = document.getElementById("notice");
  if (!notice) {
    // Older cached HTML can briefly be paired with this version of the script.
    notice = document.createElement("div");
    notice.id = "notice";
    notice.setAttribute("role", "status");
    document.body.appendChild(notice);
  }
  notice.appendChild(t);

  const bar = document.getElementById("bar"), viewport = window.visualViewport;
  function place() {
    const gap = 8, bounds = t.getBoundingClientRect();
    const start = (viewport?.offsetTop ?? 0) + gap;
    const end = start + (viewport?.height ?? window.innerHeight) - gap * 2;
    const edgeControls = $main.querySelectorAll(".capture-keys, .wbar, #ptt, #addvoice, #addphoto, #addnote");
    const focus = document.activeElement;
    const controls = [bar, $banner, ...edgeControls];
    if (focus?.matches("a, button, input, select, textarea, summary")) controls.push(focus);
    const protectedAreas = controls.map((el) => el.getBoundingClientRect())
      .filter((r) => r.height && r.bottom > start && r.top < end && r.left < bounds.right && r.right > bounds.left)
      .sort((a, b) => a.top - b.top);
    let top = start;
    for (const area of protectedAreas) {
      if (top + bounds.height + gap <= area.top) break;
      top = Math.max(top, area.bottom + gap);
    }
    t.style.top = Math.min(top, Math.max(start, end - bounds.height)) + "px";
  }
  const listeners = new AbortController();
  const options = { signal: listeners.signal, passive: true };
  window.addEventListener("scroll", place, options);
  document.addEventListener("focusin", place, options);
  viewport?.addEventListener("scroll", place, options);
  viewport?.addEventListener("resize", place, options);
  const layout = new ResizeObserver(place);
  for (const el of [bar, $banner, $main, t]) layout.observe(el);
  place();
  const timer = setTimeout(() => dismissToast(), 3200);
  dismissToast = () => { clearTimeout(timer); listeners.abort(); layout.disconnect(); t.remove(); };
}
function banner(msg) { $banner.hidden = !msg; $banner.textContent = msg || ""; }
const online = () => navigator.onLine;

class ApiError extends Error {
  constructor(status, body) { super(body?.error || `HTTP ${status}`); this.status = status; this.code = body?.error; this.body = body; }
}
async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  const uid = opts.userId ?? me?.id;   // queued sends pass their op's owner, never the current account
  if (uid) headers["X-DeckLog-User"] = uid;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  let res;
  try {
    res = await fetch(path, { method: opts.method || "GET", headers, body: opts.body, credentials: "same-origin" });
  } catch (e) { throw new ApiError(0, { error: "offline" }); }
  const ct = res.headers.get("content-type") || "";
  let body = null;
  if (ct.includes("json")) { try { body = await res.json(); } catch { body = null; } }
  if (!res.ok) {
    const err = new ApiError(res.status, body);
    if (err.code === "identity_changed") identityChanged();
    if (res.status === 401 && !opts.quiet401) { /* signed out elsewhere */ }
    throw err;
  }
  if (body === null) throw new ApiError(502, { error: "bad_response" });   // a 200 that is not JSON (captive portal, proxy) is not a success
  return body;
}

async function identityChanged() {
  banner("This tab was signed in as someone else. It has switched to the account now signed in; nothing was changed.");
  await loadIdentity();
  route();
}

// -------------------------------------------------------------- identity ---
async function loadIdentity() {
  try {
    me = await api("/api/me", { quiet401: true });
    offlineIdentity = false;
    localStorage.setItem("decklog.lastUser", JSON.stringify(me));
  } catch (e) {
    if (e.status === 0 || e.code === "bad_response") {
      const last = localStorage.getItem("decklog.lastUser");
      me = last ? JSON.parse(last) : null;   // offline: keep working as the last signed-in user
      offlineIdentity = !!me;
    } else {
      me = null;
      localStorage.removeItem("decklog.lastUser");
    }
  }
  return activateAccount();
}

function showStorageError(error) {
  banner(`Could not check the items saved on this device: ${failMsg(error)}. Free space if needed, then reopen DeckLog to retry.`);
}

async function activateAccount() {
  try {
    await box.setActive(me);
    return true;
  } catch (error) {
    showStorageError(error);
    return false;
  } finally { renderBar(); }
}

async function signIn(uid, password) {
  me = await api("/api/session", { method: "POST", json: { user_id: uid, password } });
  localStorage.setItem("decklog.lastUser", JSON.stringify(me));
  offlineIdentity = false;
  await activateAccount();
  sync();
  location.hash = "#/";
}

function loginMessage(e) {
  if (e.code === "bad_credentials") return "That user ID and password do not match. Check both and try again.";
  if (e.code === "too_many_attempts") {
    const s = Number(e.body?.retry_after) || 300, m = Math.ceil(s / 60);
    return `Too many failed attempts for this account. Try again in about ${m} minute${m === 1 ? "" : "s"}.`;
  }
  if (e.status === 0) return "Signing in needs a connection to the DeckLog server.";
  return null;
}

async function signOut() {
  try {
    if (!online()) throw new ApiError(0, { error: "offline" });
    await api("/api/logout", { method: "POST" });
  } catch (e) {
    if (e.status === 0) {   // the server cookie would survive: stay signed in rather than pretend
      const m = "Signing out needs a connection. You are still signed in; try again when you are online.";
      banner(m); toast(m); return;
    }
    if (e.code !== "signed_out") throw e;
  }
  localStorage.removeItem("decklog.lastUser");
  me = null; box.setActive(null); renderBar();
  location.hash = "#/login";
}

let barGeneration = 0, barOwner = null;
async function renderBar() {
  const generation = ++barGeneration;
  const person = me;
  const owner = person ? box.ownerKey(person) : null;
  if (owner !== barOwner || !person) $chip.hidden = true;
  barOwner = owner;

  const connected = online();
  $net.innerHTML = h`${icon(connected ? "network" : "offline")}${connected ? "Online" : "Offline"}`;
  $net.className = "chip" + (connected ? "" : " off");
  $who.hidden = !person;
  if (person) $who.innerHTML = h`${icon("user")}<span>${esc(person.name.replace(/ \(.*\)/, ""))} · ${esc(person.role)}</span>${icon("chevron-down")}`;
  const st = await box.state(person);
  // A later refresh or an identity change supersedes this queue snapshot.
  if (generation !== barGeneration || person !== me) return;
  $chip.hidden = !person || (!st.pending && !st.blocked);
  $chip.innerHTML = h`${icon(st.blocked ? "alert" : "queue")}${st.blocked ? `${st.blocked} need attention` : `${st.pending} queued`}`;
  $chip.className = "chip" + (st.blocked ? " off" : "");
}
$who.addEventListener("click", () => (location.hash = "#/account"));
window.addEventListener("online", reconnect);
async function reconnect() {
  renderBar();
  if (!me) return;
  const was = me.id;
  const ready = await loadIdentity();  // confirm identity before sending its queue
  if (offlineIdentity) return;
  if (!me || me.id !== was) {      // signed out or switched elsewhere: never send the old user's queue
    banner(me ? `Signed in as ${me.name} now. Items queued by the previous account stay on this device until that account signs in again.` : "");
    route();
    return;
  }
  if (ready) banner("");
  sync();
}
window.addEventListener("offline", renderBar);
box.onChange(() => renderBar());

// ------------------------------------------------------------------ sync ---
async function send(op) {
  const as = { userId: op.userId };   // act as the op's owner; the server answers 409 identity_changed on a mismatch
  if (op.kind === "visit") return api("/api/visits", { method: "POST", json: op.payload, ...as });
  if (op.kind === "capture") {
    const cap = await box.get("captures", op.captureId);
    if (!cap) throw new ApiError(400, { error: "capture_missing_locally" });
    const fd = new FormData();
    fd.set("id", cap.id); fd.set("visit_id", cap.visitId); fd.set("kind", cap.kind);
    fd.set("text", cap.text || ""); fd.set("caption", cap.caption || ""); fd.set("created_at", cap.created_at);
    fd.set("transcript_by", cap.transcript_by || "");
    if (cap.blob) fd.set("file", cap.blob, cap.kind === "photo" ? "photo.jpg" : "voice.webm");
    return api("/api/captures", { method: "POST", body: fd, ...as });
  }
  if (op.kind === "capture-edit") return api(`/api/captures/${op.captureId}`, { method: "PATCH", json: op.payload, ...as });
  if (op.kind === "media-delete") {
    try { return await api(`/api/captures/${op.captureId}/media`, { method: "DELETE", ...as }); }
    catch (e) { if (e.status === 404) return null; throw e; }   // already gone is success
  }
  if (op.kind === "wrapup") return api(`/api/visits/${op.visitId}/wrapup`, { method: "POST", json: op.payload, ...as });
  throw new ApiError(400, { error: "unknown_op" });
}

let staleView = false;   // a background sync changed state while the screen had unsaved input
function screenDirty() {
  if (micState?.busy()) return true;
  for (const el of $main.querySelectorAll("textarea, input, select")) {
    if (el.type === "file") { if (el.files?.length) return true; }
    else if (el.type === "checkbox" || el.type === "radio") { if (el.checked !== el.defaultChecked) return true; }
    else if (el.tagName === "SELECT") { const d = [...el.options].findIndex((o) => o.defaultSelected); if (el.selectedIndex !== (d < 0 ? 0 : d)) return true; }
    else if (el.value !== el.defaultValue) return true;
  }
  return false;
}
const visitStat = (vop, onServer) => ((vop ? vop.status === "sent" : onServer) ? '<span class="status-s">synced</span>' : '<span class="status-q">saved on device, queued</span>');
async function refreshInPlace() {   // update sync indicators without rebuilding the screen
  const m = location.hash.match(/^#\/visit\/([^/?]+)$/);
  if (!m) return;
  const ops = (await box.state(me)).items;
  $main.querySelectorAll("[data-cs]").forEach((el) =>
    (el.innerHTML = capStatus(ops, el.dataset.cs, el.dataset.confirmed === "1")));
  const vs = $main.querySelector("[data-vstat]");
  if (vs) vs.innerHTML = visitStat(ops.find((o) => o.kind === "visit" && o.visitId === decodeURIComponent(m[1])), vs.dataset.remote === "1");
}
async function sync() {
  if (!me || !online() || offlineIdentity) return;
  let r;
  try { r = await box.flush(me, send); } catch (error) { showStorageError(error); return; }
  if (r.sent) { toast(`Synced ${r.sent} item${r.sent > 1 ? "s" : ""}`); }
  await renderBar();
  if ((r.sent || staleView) && /^#\/(visit|outbox|wrapup)/.test(location.hash)) {
    if (screenDirty()) { staleView = true; await refreshInPlace(); }   // never wipe what the user is typing
    else route(true);
  }
}
setInterval(sync, 20000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });

// -------------------------------------------------------- cached reads ----
async function cachedGet(key, path) {
  const owner = box.ownerKey(me);
  if (online() && !offlineIdentity) {
    try {
      const data = await api(path);   // throws bad_response (502) for a non-JSON 200
      await box.put("cache", { key: `${owner}|${key}`, owner, data, savedAt: new Date().toISOString() });
      return { data, cachedAt: null };
    } catch (e) { if (e.status !== 0 && !(e.status >= 500)) throw e; }   // network failure or 5xx: use the saved copy
  }
  const hit = await box.get("cache", `${owner}|${key}`);
  if (!hit) throw new ApiError(0, { error: "offline_not_cached" });
  return { data: hit.data, cachedAt: hit.savedAt };
}

// ---------------------------------------------------------------- routes ---
const routes = [
  [/^#\/login$/, viewLogin],
  [/^#\/account$/, viewAccount],
  [/^#\/?$/, viewHome],
  [/^#\/loc\/([^/?]+)(?:\/(brief|timeline|page|equipment))?$/, viewLocation],
  [/^#\/visit\/([^/?]+)$/, viewVisit],
  [/^#\/wrapup\/([^/?]+)(?:\?cap=(.+))?$/, viewWrapUp],
  [/^#\/source\/([^/?]+)(?:\?from=(.+))?$/, viewSource],
  [/^#\/review$/, viewReview],
  [/^#\/search(?:\?q=(.*))?$/, viewSearch],
  [/^#\/outbox$/, viewOutbox],
];
// A screen that loads data before drawing checks this gate just before it writes: a newer navigation wins, and a
// background refresh gives way if the user started typing while the data was loading.
let routeSeq = 0, routeBg = false;
let displayedHash = null;
function renderGate() {
  const my = routeSeq, bg = routeBg;
  return () => my !== routeSeq || (bg && screenDirty() && (staleView = true));
}
async function route(bg = false) {
  staleView = false;
  const seq = ++routeSeq; routeBg = bg === true;
  releaseMic();
  const hash = location.hash || "#/";
  if (!me && hash !== "#/login") { location.hash = "#/login"; return; }
  for (const [re, fn] of routes) {
    const m = hash.match(re);
    if (m) {
      try { await fn(...m.slice(1).map((x) => (x ? decodeURIComponent(x) : x))); }
      catch (e) { if (seq === routeSeq) showError(e); }
      if (seq === routeSeq) {
        routeBg = false;
        if (displayedHash !== hash) {
          displayedHash = hash;
          window.scrollTo({ top: 0, behavior: "instant" });
        }
        const name = hash.split("/", 3)[1];
        const screen = name?.split("?")[0];
        $main.dataset.screen = screen === "loc" ? (m[2] === "page" ? "history" : m[2] || "brief")
          : screen || "locations";
        if (fn === viewVisit || fn === viewWrapUp || fn === viewOutbox || fn === viewLogin) renderBar();
      }
      $main.focus({ preventScroll: true });
      return;
    }
  }
  $main.dataset.screen = "error";
  $main.innerHTML = `<p>Not found. <a href="#/">Home</a></p>`;
}
window.addEventListener("hashchange", () => { banner(""); route(); });

function showError(e) {
  if (e.code === "signed_out") { me = null; location.hash = "#/login"; return; }
  if (e.code === "offline_not_cached") {
    $main.innerHTML = `<div class="card"><h1>Offline</h1><p>This screen was not saved on this device for ${esc(me?.name || "this account")}. Open it once while online, or use <b>Save for offline</b> on a brief.</p><p><a href="#/">Back to locations</a></p></div>`;
    return;
  }
  if (e.status === 404) { $main.innerHTML = `<div class="card"><h1>Not available</h1><p>This item does not exist or you are not allowed to open it.</p><p><a href="#/">Home</a></p></div>`; return; }
  $main.innerHTML = `<div class="card"><h1>Something went wrong</h1><p>${esc(e.code || e.message)}</p><p><a href="#/">Home</a></p></div>`;
}

// ----------------------------------------------------------------- views ---
async function viewLogin() {
  let info;
  try { info = await api("/api/personas"); } catch (e) {
    $main.innerHTML = `<div class="card"><h1>Sign in</h1><p>Signing in needs a connection to the DeckLog server.</p></div>`; return;
  }
  const demo = !!info.demo, hint = info.password_hint || "";
  const byWs = {};
  (info.personas || []).forEach((p) => (byWs[p.workspace] ??= []).push(p));
  const fields = demo
    ? h`<p>Signing in as <b id="pw-who"></b></p>`
    : h`<label for="uid">User ID</label><input type="text" id="uid" autocomplete="username" autocapitalize="none" spellcheck="false" required>`;
  const demoHelp = demo
    ? h`<p class="small muted">Demo mode: every synthetic account uses the password <b>${esc(hint)}</b></p>
        <button type="button" id="use-demo" class="secondary">Use demo password</button>`
    : "";
  $main.innerHTML = h`<div class="screen-head"><h1>${demo ? "Choose a demo persona" : "Sign in"}</h1></div>
    <div class="signin-layout">
    ${demo ? h`<div class="persona-bank"><p class="sub">Synthetic, local-only accounts. The server checks the password and issues the session; names typed into requests are never trusted.</p>
      ${Object.entries(byWs).map(([ws, ps]) => h`<section class="persona-group"><h2>${esc(ws)}</h2><ul class="list">${ps.map((p) => h`
        <li><button class="persona secondary" data-uid="${esc(p.id)}" aria-pressed="false"><span>${esc(p.name)}</span><small>${esc(p.role)}</small></button></li>`).join("")}</ul></section>`).join("")}</div>`
      : `<p class="sub">Sign in with the user ID and password your administrator gave you.</p>`}
    <form class="card signin-console" id="login-form" ${demo ? "hidden" : ""}>
      ${fields}
      <label for="pw">Password</label><input type="password" id="pw" autocomplete="current-password" required>
      ${demoHelp}
      <p id="login-error" class="login-err" role="alert"></p>
      <div class="row"><button type="submit" id="signin-submit">Sign in</button></div>
    </form></div>`;
  const form = document.getElementById("login-form"), pw = document.getElementById("pw"), err = document.getElementById("login-error");
  let chosen = null;
  $main.querySelectorAll("[data-uid]").forEach((b) => b.addEventListener("click", () => {
    chosen = b.dataset.uid;
    $main.querySelectorAll("[data-uid]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    document.getElementById("pw-who").textContent = b.querySelector("span").textContent;
    err.textContent = ""; pw.value = ""; form.hidden = false; pw.focus();
  }));
  const useDemo = document.getElementById("use-demo");
  if (useDemo) useDemo.onclick = () => { pw.value = hint; pw.focus(); };
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const uid = demo ? chosen : document.getElementById("uid").value.trim();
    const btn = document.getElementById("signin-submit");
    err.textContent = "";
    if (!uid || !pw.value) { err.textContent = "Enter your password."; return; }
    btn.disabled = true;
    try { await signIn(uid, pw.value); } catch (e) {
      btn.disabled = false;
      const m = loginMessage(e);
      if (m) { err.textContent = m; pw.select(); } else showError(e);
    }
  };
}

async function viewAccount() {
  const st = await box.state(me);
  $main.innerHTML = h`<div class="screen-head"><h1>${esc(me.name)}</h1><p class="sub">${esc(me.role)} · ${esc(me.workspace || me.ws)}${offlineIdentity ? " · offline, using this device's last sign-in" : ""}</p></div>
    <div class="card"><p>${st.pending} item(s) queued on this device for this account, ${st.blocked} need attention.</p>
    <p class="small muted">Queued items stay on this device under this account. Switching accounts never sends them as someone else; they sync when you sign back in.</p></div>
    <div class="row"><button id="switch" class="secondary">Switch account</button><button id="out" class="ghost">Sign out</button></div>`;
  document.getElementById("switch").onclick = () => (location.hash = "#/login");
  document.getElementById("out").onclick = () => signOut().catch(showError);
}

async function viewHome() {
  const { data, cachedAt } = await cachedGet("locations", "/api/locations");
  const ships = data.filter((l) => l.kind === "ship"), sites = data.filter((l) => l.kind === "cell_site");
  const local = (await box.byOwner("visits", box.ownerKey(me))).filter((v) => v.status !== "wrapped").sort((a, b) => (a.started_at < b.started_at ? 1 : -1));
  const card = (l) => h`<li class="card location-entry"><a class="loc" href="#/loc/${esc(l.id)}">
      <span><strong>${esc(l.name)}</strong><small>${l.kind === "ship" ? "Vessel code" : "Site ID"} ${esc(l.code)} · ${l.visits} visits · last ${esc(l.last_visit || "none")}</small></span>${icon("chevron-right")}</a></li>`;
  $main.innerHTML = h`
    <div class="screen-head"><h1>Locations</h1></div>
    <div class="location-tools"><form id="sf" role="search" class="row"><label class="sr" for="q" style="position:absolute;left:-999px">Search</label>
      <input id="q" type="search" placeholder="Search place, equipment alias, issue or note ID" style="flex:1">
      <button type="submit">${icon("search")}Search</button></form>
    ${me.role === "reviewer" ? `<a class="btn" href="#/review">${icon("queue")}Open review queue</a>` : ""}</div>
    ${local.length ? h`<h2>Your open visits on this device</h2><ul class="list">${local.map((v) => h`<li class="card"><a class="loc" href="#/visit/${esc(v.id)}"><span><strong>${esc(v.location)}</strong><small>${esc(v.purpose)} · started ${esc(fmtTime(v.started_at))}</small></span>${icon("chevron-right")}</a></li>`).join("")}</ul>` : ""}
    <div class="location-registers">
      <section class="location-register"><h2>${icon("ship")}Ships (${ships.length})</h2><ul class="list">${ships.map(card).join("")}</ul></section>
      <section class="location-register"><h2>${icon("tower")}Cell sites (${sites.length})</h2><ul class="list">${sites.map(card).join("")}</ul></section>
    </div>
    <p class="small muted">${cachedAt ? `Saved on this device ${esc(fmtTime(cachedAt))}.` : `Live from Relate.`}</p>`;
  document.getElementById("sf").onsubmit = (e) => { e.preventDefault(); location.hash = "#/search?q=" + encodeURIComponent(document.getElementById("q").value); };
}

function cite(l, from) {
  const rel = l.related ? " rel" : "";
  const where = l.related ? ` · ${esc(l.location)}` : "";
  return h`<a class="cite${rel}" href="#/source/${esc(l.sid)}${from ? "?from=" + esc(from) : ""}" aria-label="Source ${esc(l.sid)}, ${esc(l.date)}${l.related ? ", " + esc(l.location) : ""}">${esc(l.sid)} · ${esc(l.date)}${where}</a>`;
}

async function viewLocation(loc, tab = "brief") {
  const gate = renderGate();
  const { data: d, cachedAt: c1 } = await cachedGet(`loc|${loc}`, `/api/locations/${loc}`);
  const L = d.location;
  const area = L.area_label;
  const tabs = [["brief", "Mission Brief"], ["equipment", "Equipment"], ["timeline", "Timeline"], ["page", "Field page"]];
  let body = "";
  if (tab === "brief") body = await briefHtml(loc);
  if (tab === "equipment") body = h`<ul class="list">${d.equipment.map((e) => h`<li class="card"><strong>${esc(e.label)}</strong> <span class="pill">${esc(e.id)}</span>
      <div class="small">Model <b>${esc(e.model)}</b> (${esc(e.cls)}) · ${esc(area)}: ${esc(e.area)}</div>
      <div class="small muted">Also called: ${esc(e.aliases.join(", "))}</div></li>`).join("")}</ul>`;
  if (tab === "timeline") body = h`${d.timeline.map((v) => h`<div class="card record-row"><div class="row record-head" style="justify-content:space-between"><strong>${esc(v.date)} · ${esc(v.purpose)}</strong><span class="pill">${esc(v.status)}</span></div>
      <div class="small muted">By ${esc(v.by)} · visit ${idTag(v.id)}${v.report_version > 1 ? ` · report v${esc(v.report_version)}` : ""}</div>
      ${v.sources.length ? h`<ul class="list">${v.sources.map((s) => h`<li class="line">${cite({ ...s, related: false })} ${s.finding_status === "superseded" ? '<span class="pill warn">superseded</span>' : ""} ${esc(s.text)}</li>`).join("")}</ul>` : `<p class="small empty">No shared notes from this visit.</p>`}
      ${v.report ? h`<details><summary>Approved visit report (approved by ${esc(v.report_approver)})</summary><pre class="body">${esc(v.report)}</pre></details>` : ""}</div>`).join("") || `<p class="empty">No visits yet.</p>`}`;
  if (tab === "page") body = d.pages.length ? h`${d.pages.map((p, i) => h`<div class="card record-row record-history${i === 0 ? " record-current" : ""}"><div class="row record-head" style="justify-content:space-between"><strong>Version ${p.version}${i === 0 ? " (current)" : ""}</strong><span class="small muted">${esc(fmtTime(p.at))} · approved by ${esc(p.approver)}</span></div>
      ${i === 0 ? h`<pre class="body">${esc(p.body)}</pre>` : h`<details><summary>Show previous version</summary><pre class="body">${esc(p.body)}</pre></details>`}
      <div class="small">Cites: ${p.cites.map((s) => cite({ sid: s, date: "", related: false }).replace(" · </a>", "</a>")).join(" ")}</div></div>`).join("")}` : `<p class="empty">No field page yet.</p>`;
  if (gate()) return;
  const actionLabel = me.role === "technician" ? "Visit actions" : "Brief actions";
  const viewLabel = tabs.find(([key]) => key === tab)[1];
  $main.innerHTML = h`<div class="location-layout">
    <div class="screen-head location-head">
      <div class="location-shortcuts">
        <p class="small screen-back"><a href="#/">${icon("back")}All locations</a></p>
        <button type="button" class="location-quick-key" data-jump="location-tools" aria-controls="location-tools">${actionLabel}</button>
      </div>
      <h1>${esc(L.name)}</h1>
      <p class="sub">${L.kind === "ship" ? "Ship · vessel code" : "Cell site · site ID"} <b>${esc(L.code)}</b> · ${esc(area.toLowerCase())}s: ${esc([...new Set(d.equipment.map((e) => e.area))].join(", "))}</p>
    </div>
    <section class="location-body" id="location-body" tabindex="-1" aria-label="${viewLabel}">
      <nav class="tabs" aria-label="Location views">${tabs.map(([k, t]) => h`<a href="#/loc/${esc(loc)}/${k}" ${k === tab ? 'aria-current="page"' : ""}>${t}</a>`).join("")}</nav>
      <div class="location-readout" data-location-view="${esc(tab)}">${body}</div>
      <p class="small muted">${c1 ? `Saved on this device ${esc(fmtTime(c1))}.` : "Live from Relate."}</p>
    </section>
    <section class="location-tools" id="location-tools" tabindex="-1" aria-label="${actionLabel}">
      <button type="button" class="location-quick-key" data-jump="location-body" aria-controls="location-body">${icon("back")}Back to ${viewLabel}</button>
      ${me.role === "technician" ? `<form id="startf" class="card startcard"><label for="purpose">Purpose of this visit</label>
        <div class="row nowrap"><input type="text" id="purpose" value="Field visit" maxlength="120" autocomplete="off" style="flex:1"><button type="submit" id="start">Start visit here</button></div></form>` : ""}
      <div class="row screen-actions"><a class="btn secondary" href="/api/brief/${esc(loc)}.pdf" target="_blank" rel="noopener">${icon("file")}Brief PDF</a>
        <button id="save" class="secondary">Save brief for offline</button></div>
    </section>
  </div>`;
  const startf = document.getElementById("startf");
  if (startf) startf.onsubmit = (e) => { e.preventDefault(); startVisit(L, document.getElementById("purpose").value.trim()).catch(showError); };
  document.getElementById("save").onclick = async () => {
    try {
      const b = await api(`/api/brief/${loc}`);
      await box.put("briefs", { key: `${box.ownerKey(me)}|${loc}`, owner: box.ownerKey(me), loc, brief: b, savedAt: new Date().toISOString() });
      await cachedGet(`loc|${loc}`, `/api/locations/${loc}`);
      toast("Brief saved on this device for " + me.name.replace(/ \(.*\)/, ""));
    } catch (e) { toast(e.status === 0 ? "Connect to save the latest brief" : "Could not save: " + e.code); }
  };
  wireMedia();
}

async function briefHtml(loc) {
  let b, savedAt = null;
  const key = `${box.ownerKey(me)}|${loc}`;
  if (online() && !offlineIdentity) {
    try { b = await api(`/api/brief/${loc}`); } catch (e) { if (e.status !== 0 && !(e.status >= 500)) throw e; }
  }
  if (!b) {
    const hit = await box.get("briefs", key);
    if (!hit) return `<div class="card"><p class="empty">Offline and this brief was not saved on this device. Use <b>Save brief for offline</b> while connected.</p></div>`;
    b = hit.brief; savedAt = hit.savedAt;
  }
  const line = (l) => h`<li class="line">${l.equipment ? `<span class="eq">${esc(l.equipment)}:</span> ` : ""}${esc(l.text)} ${cite(l, loc)}</li>`;
  return h`
    <p class="small muted brief-meta">${savedAt ? `Saved copy from ${esc(fmtTime(savedAt))}` : `Generated ${esc(fmtTime(b.generated_at))}`} · evidence through ${esc(b.evidence_through || "n/a")}${b.pending_count ? ` · ${b.pending_count} submission(s) awaiting review, not included` : ""}</p>
    <nav class="brief-index" aria-label="Brief sections">
      ${jumpKey("brief-local", "Known here", true)}
      ${jumpKey("brief-related", "Related elsewhere")}
    </nav>
    <div class="brief-readout">
    ${b.summary.length ? h`<div class="card brief-summary"><h2 style="margin-top:0">Summary</h2><ul class="list">${b.summary.map((s) => h`<li class="line">${esc(s.text)} <span class="cite">${esc(s.sid)} · ${esc(s.date)}${s.location !== b.location.name ? " · " + esc(s.location) : ""}</span></li>`).join("")}</ul></div>` : ""}
    <section class="card brief-local" id="brief-local" tabindex="-1" aria-labelledby="brief-local-heading"><h2 id="brief-local-heading" style="margin-top:0">Known here <span class="pill ok">${b.local.length} approved</span></h2>
      ${b.local.length ? `<ul class="list">${b.local.slice(0, 6).map(line).join("")}</ul>` : `<p class="empty">No approved observations recorded here yet.</p>`}
      ${b.local.length > 6 ? `<details><summary>${b.local.length - 6} older approved notes</summary><ul class="list">${b.local.slice(6).map(line).join("")}</ul></details>` : ""}</section>
    <section class="card related-card brief-related" id="brief-related" tabindex="-1" aria-labelledby="brief-related-heading"><h2 id="brief-related-heading" style="margin-top:0">Related observations elsewhere <span class="pill rel">same equipment model</span></h2>
      ${b.related.length ? h`<ul class="list">${b.related.slice(0, 4).map((l) => h`<li class="line"><div class="related-origin"><b>${esc(l.location)}</b> · same <b>${esc(l.model)}</b> as this ${esc(l.via.here_equipment.toLowerCase())}${l.contested ? ' <span class="pill warn">disputed there, unresolved</span>' : ""}</div>${esc(l.text)} ${cite(l, loc)}
        <a class="small why" href="#/source/${esc(l.sid)}?from=${esc(loc)}">Why is this related?</a></li>`).join("")}</ul>
        ${b.related.length > 4 ? h`<details><summary>${b.related.length - 4} more related notes</summary><ul class="list">${b.related.slice(4).map((l) => h`<li class="line"><b>${esc(l.location)}</b> (${esc(l.model)}): ${esc(l.text)} ${cite(l, loc)}</li>`).join("")}</ul></details>` : ""}` : `<p class="empty">No approved observations on the same equipment models at other locations.</p>`}
      <p class="caveat">${esc(b.caveat)}</p></section>
    ${b.conflicts.map((c) => h`<div class="card conflict"><h3 style="margin-top:0">Unresolved disagreement: ${esc(c.equipment)}</h3>
      <p>${esc(c.b_text)} ${cite({ sid: c.b_sid, date: c.b_date })}</p><p><i>versus</i></p><p>${esc(c.a_text)} ${cite({ sid: c.a_sid, date: c.a_date })}</p>
      <p class="small muted">No reviewer has resolved this. Both approved sources are shown.</p></div>`).join("")}
    ${b.missing.length ? h`<div class="card missing"><h3 style="margin-top:0">Missing evidence</h3><ul class="list">${b.missing.map((m) => h`<li class="line">No approved record yet for the ${esc(m.equipment.toLowerCase())} (${esc(m.equipment_id)}, ${esc(m.model)}).</li>`).join("")}</ul></div>` : ""}
    ${b.retired.length ? h`<p class="small muted">Retired advice kept in history only: ${b.retired.map((r) => h`<a href="#/source/${esc(r.sid)}">${esc(r.sid)}</a> (${esc(r.date)}, ${esc(r.location)}, superseded by ${esc(r.superseded_by)})`).join("; ")}</p>` : ""}
    ${b.report ? h`<div class="card"><h3 style="margin-top:0">Latest approved visit report</h3><pre class="body">${esc(b.report.body)}</pre><p class="small muted">Visit ${idTag(b.report.visit_id)} · ${esc(b.report.date)} · approved by ${esc(b.report.approver)}</p></div>` : ""}
    ${b.photo ? h`<div class="card"><h3 style="margin-top:0">Shared photo</h3><img class="thumb" data-src="/api/sources/${esc(b.photo.sid)}/media" alt="${esc(b.photo.text)}"><p class="small">${esc(b.photo.text)} ${cite(b.photo)}</p></div>` : ""}</div>`;
}

async function wireMedia() {
  // Media loads through the authenticated API (same permission as opening it directly).
  for (const el of $main.querySelectorAll("img[data-src], audio[data-src]")) {
    const isImg = el.tagName === "IMG";
    try {
      const r = await fetch(el.dataset.src, { credentials: "same-origin" });
      if (r.ok) el.src = URL.createObjectURL(await r.blob());
      else el.replaceWith(Object.assign(document.createElement("p"), { className: "small empty", textContent: isImg ? "Photo not available to you." : "Recording not available." }));
    } catch { if (isImg) el.alt = "Photo needs a connection."; }
  }
}

async function viewSource(sid, from) {
  const s = await api(`/api/sources/${sid}`);
  let path = "";
  if (from && from !== s.location_id && s.status === "approved") {
    try {
      const p = await api(`/api/path?loc=${encodeURIComponent(from)}&sid=${encodeURIComponent(sid)}`);
      path = p.paths.length ? h`<div class="card related-card"><h2 style="margin-top:0">Why this is related (live Relate path)</h2>
        ${p.plain.map((t) => `<p>${esc(t)}</p>`).join("")}
        ${p.paths.map((r) => {
          // The traversal runs out from this location to the shared model and back in to the other one:
          // the first half of the edges point forward, the second half point back toward the model.
          const half = r.rels.length / 2;
          const edge = (rel, fwd) => `<span class="edge">${fwd ? "" : "&lt;"}-[:${esc(rel)}]-${fwd ? "&gt;" : ""}</span>`;
          const node = (id) => `<span class="node">${esc(id)}</span>`;
          return h`<div class="path" aria-label="Equipment path">${r.ids.map((id, i) => node(id) + (i < r.rels.length ? edge(r.rels[i], i < half) : "")).join("")}</div>
            <div class="path" aria-label="Finding and evidence">${node(r.fid)}${edge("CONCERNS", true)}${node(r.other_equipment_id)}</div>
            <div class="path" aria-label="Finding and evidence">${node(r.fid)}${edge("EVIDENCED_BY", true)}${node(r.sid)}</div>`;
        }).join("")}</div>`
        : `<div class="card"><p class="empty">No shared-model path connects this source to that location.</p></div>`;
    } catch (e) { path = ""; }
  }
  const pill = { approved: "ok", pending: "warn", rejected: "bad", withdrawn: "bad" }[s.status] || "";
  $main.innerHTML = h`<div class="screen-head"><p class="small screen-back"><a href="${from ? "#/loc/" + esc(from) : "#/"}">${icon("back")}Back</a></p>
    <h1>Source ${esc(s.sid)}</h1>
    <p class="sub"><span class="pill ${pill}">${esc(s.status)}</span> ${s.finding_status === "superseded" ? `<span class="pill warn">superseded by ${esc(s.superseded_by)}</span>` : ""} ${esc(s.date)} · <a href="#/loc/${esc(s.location_id)}">${esc(s.location)}</a></p></div>
    <div class="card source-readout"><p style="font-size:1.05rem">${esc(s.text)}</p>
      <p class="small muted">Shared by ${esc(s.by)} from visit ${idTag(s.visit_id)} (${esc(s.visit_date)}, ${esc(s.purpose)})${s.equipment ? ` · ${esc(s.equipment)} (${esc(s.equipment_id)}, ${esc(s.model)})` : ""}</p>
      ${s.decision ? h`<p class="small">${s.decision === "approved" ? "Approved" : "Rejected"} by <b>${esc(s.reviewer)}</b> ${esc(fmtTime(s.decided_at))}${s.review_note ? " · " + esc(s.review_note) : ""}</p>` : `<p class="small muted">Not yet reviewed.</p>`}
      ${s.has_media ? h`<img class="thumb" data-src="/api/sources/${esc(s.sid)}/media" alt="Photo shared with ${esc(s.sid)}">` : ""}
      <p class="small muted">This is the technician-authorized wording. Original private notes are never shown to others.</p></div>
    ${path}`;
  wireMedia();
}

async function viewSearch(q = "") {
  $main.innerHTML = h`<h1>Search</h1><form id="sf" role="search" class="row"><input id="q" type="search" value="${esc(q)}" aria-label="Search" style="flex:1" placeholder="e.g. chart sync, status screen, PC-03, alder"><button>Search</button></form><div id="res"></div>`;
  document.getElementById("sf").onsubmit = (e) => { e.preventDefault(); location.hash = "#/search?q=" + encodeURIComponent(document.getElementById("q").value); };
  if (!q) return;
  const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
  document.getElementById("res").innerHTML = h`
    ${r.locations.length ? h`<h2>Places</h2><ul class="list">${r.locations.map((l) => h`<li class="card"><a href="#/loc/${esc(l.id)}">${esc(l.name)}</a> <span class="small muted">${esc(l.code)}</span></li>`).join("")}</ul>` : ""}
    <h2>Approved evidence (${r.results.length})</h2>
    ${r.results.length ? h`<ul class="list">${r.results.map((x) => h`<li class="card"><b><a href="#/loc/${esc(x.location_id)}">${esc(x.location)}</a></b>${x.equipment ? " · " + esc(x.equipment) + " (" + esc(x.model) + ")" : ""}<div>${esc(x.text)} ${cite({ ...x, related: false })}</div></li>`).join("")}</ul>` : `<p class="empty">No approved evidence matches “${esc(q)}”.</p>`}
    ${r.history.length ? h`<details><summary>History only (${r.history.length} superseded)</summary><ul class="list">${r.history.map((x) => h`<li class="line">${esc(x.location)}: ${esc(x.text)} ${cite({ ...x, related: false })}</li>`).join("")}</ul></details>` : ""}`;
}

// ---------------------------------------------------------- field visit ---
const failMsg = (e) => (e?.name === "QuotaExceededError" ? "this device is out of storage" : e?.message || String(e));
async function startVisit(L, purpose) {
  const id = box.newId("v");
  const visit = { id, owner: box.ownerKey(me), location_id: L.id, location: L.name, kind: L.kind,
    purpose: purpose || "Field visit", started_at: new Date().toISOString(), status: "open" };
  try {
    await box.put("visits", visit);  // persisted before it is shown as started
    await box.enqueue(me, { kind: "visit", visitId: id, payload: { id, location_id: L.id, purpose: visit.purpose, started_at: visit.started_at } });
  } catch (e) { box.del("visits", id).catch(() => {}); toast(`Could not start the visit: ${failMsg(e)}`); return; }
  location.hash = "#/visit/" + id;
  sync();
}

function capStatus(ops, cid, confirmed) {
  const op = ops.find((o) => o.kind === "capture" && o.captureId === cid);
  if (confirmed || op?.status === "sent") return `<span class="status-s small">✓ synced</span>`;
  if (!op) return `<span class="status-b small">saved on device · sync unconfirmed</span>`;
  if (op.status === "blocked") return `<span class="status-b small">needs attention (${esc(op.lastError)})</span>`;
  return `<span class="status-q small">saved on device · queued${op.attempts ? ` (${op.attempts} tries)` : ""}</span>`;
}

const canServer = () => online() && !offlineIdentity;
const liveShare = (c) => c.share_status === "pending" || c.share_status === "approved";
const sameDay = (iso) => String(iso || "").slice(0, 10);

// The owner's view of a visit: the copy on this device (IndexedDB) merged with the server copy when
// reachable, so a visit captured on another device or browser profile opens here too.
async function loadVisit(vid) {
  const owner = box.ownerKey(me);
  let lv = await box.get("visits", vid);
  if (lv && lv.owner !== owner) lv = null;
  const ops = (await box.state(me)).items;
  const vop = ops.find((o) => o.kind === "visit" && o.visitId === vid);
  let sv = null;
  const unsynced = !!lv && !!vop && vop.status !== "sent";   // the server cannot know it yet
  if (!unsynced && canServer()) {
    try { sv = await api(`/api/visits/${encodeURIComponent(vid)}`); }
    catch (e) {
      if (e.status === 404 && !lv) throw e;                    // not yours, or it does not exist
      if (e.status !== 404 && e.status !== 0 && !(e.status >= 500)) throw e;
    }
  }
  if (!lv && !sv) throw new ApiError(0, { error: "offline_not_cached" });
  if (!lv && !sv.captures) return { readonly: sv };           // someone else's visit: read-only view
  const v = lv ? { ...lv } : { id: vid, owner, location_id: sv.location_id, location: sv.location, kind: sv.kind,
    purpose: sv.purpose, started_at: sv.started_at || sv.date, status: "open" };
  const byId = new Map();
  for (const r of sv?.captures || []) byId.set(r.id, { id: r.id, confirmed: true, kind: r.kind, text: r.text, caption: r.caption, created_at: r.created_at,
    transcript_by: r.transcript_by, hasMedia: !!r.has_media, sid: r.sid, shared_text: r.shared_text, share_status: r.share_status,
    media_shared: !!r.media_shared, equipment_id: r.equipment_id });
  for (const c of (await box.byOwner("captures", owner)).filter((x) => x.visitId === vid)) {
    byId.set(c.id, { ...(byId.get(c.id) || {}), id: c.id, kind: c.kind, text: c.text, caption: c.caption, created_at: c.created_at,
      transcript_by: c.transcript_by, blob: c.blob, hasMedia: !!c.blob, local: true });
  }
  const deleting = new Set(ops.filter((o) => o.kind === "media-delete" && o.status !== "sent").map((o) => o.captureId));
  for (const c of byId.values()) if (deleting.has(c.id)) c.hasMedia = false;
  const caps = [...byId.values()].sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0));
  const wrapQueued = ops.some((o) => o.kind === "wrapup" && o.visitId === vid && o.status !== "sent");
  const wrapped = v.status === "wrapped" || sv?.status === "ended" || wrapQueued;
  return { v, lv, sv, caps, ops, vop, wrapped, wrapQueued, remote: !vop };
}

function shareState(c, vid, date, wrapped) {
  const st = c.share_status;
  if (st === "pending" || st === "approved") {
    return h`<div class="sharebox ${st === "approved" ? "ok" : "wait"}"><span class="pill ${st === "approved" ? "ok" : "warn"}">Shared · ${st === "approved" ? "approved" : "waiting for review"}</span> ${cite({ sid: c.sid, date })}
      <div class="small">Shared as: ${esc(c.shared_text)}</div></div>`;
  }
  if (st === "withdrawn" || st === "rejected") {
    return h`<div class="sharebox bad"><span class="pill bad">${esc(st)}</span> ${cite({ sid: c.sid, date })}
      <div class="small">Was shared as: ${esc(c.shared_text)}</div>
      <a class="btn secondary" data-again="${esc(c.id)}" href="#/wrapup/${esc(vid)}?cap=${encodeURIComponent(c.id)}">Share again</a></div>`;
  }
  return wrapped ? `<span class="pill">private</span>` : "";
}

function reportCard(sv) {
  if (!sv?.report) return "";
  const r = sv.report, n = sv.newer_report, approved = r.status === "approved";
  return h`<div class="card record-row visit-report" data-report="${esc(r.id)}"><h2 style="margin-top:0">${approved ? "Approved" : "Draft"} visit report v${esc(r.version)}</h2>
    ${approved ? "" : `<p class="small status-q">Report v${esc(r.version)} is waiting for review</p>`}
    <pre class="body">${esc(r.body)}</pre>
    ${n && n.id !== r.id ? (n.status === "proposed" ? `<p class="small status-q" data-newer="${esc(n.version)}">Report v${esc(n.version)} is waiting for review</p>` : `<p class="small muted">Report v${esc(n.version)} was ${esc(n.status)}.</p>`) : ""}</div>`;
}

async function viewVisit(vid) {
  const gate = renderGate();
  const ctx = await loadVisit(vid);
  if (gate()) return;
  if (ctx.readonly) {
    const sv = ctx.readonly;
    $main.innerHTML = h`<div class="screen-head"><h1>Visit ${esc(sv.date)} · ${esc(sv.location)}</h1><p class="sub">${esc(sv.purpose)} · ${esc(sv.status)} · by ${esc(sv.by)}</p></div>
      ${(sv.captures || []).map((c) => h`<div class="card"><span class="pill">${esc(c.kind)}</span> ${c.sid ? cite({ sid: c.sid, date: sv.date }) + ` <span class="pill">${esc(c.share_status)}</span>` : '<span class="pill">private</span>'}<div class="private">${esc(c.text || c.caption)}</div></div>`).join("")}
      ${(sv.sources || []).map((s) => h`<div class="card">${cite({ ...s })} <span class="pill">${esc(s.status)}</span> ${esc(s.text)}</div>`).join("")}`;
    return;
  }
  const { v, sv, caps, ops, vop, wrapped, wrapQueued } = ctx;
  const date = sv?.date || sameDay(v.started_at);
  const sharedAny = caps.some(liveShare) || (sv?.sources || []).some((s) => s.status === "pending" || s.status === "approved") || sv?.report?.status === "approved";
  const canShareMore = caps.some((c) => !liveShare(c));
  const media = (c, tag) => (c.blob ? `data-blob="${esc(c.id)}"` : `data-src="/api/captures/${esc(c.id)}/media"`);
  $main.innerHTML = h`<div class="screen-head"><p class="small screen-back"><a href="#/loc/${esc(v.location_id)}">${icon("back")}${esc(v.location)}</a></p>
    <h1>Visit · ${esc(v.location)}</h1>
    <p class="sub">${esc(v.purpose)} · started ${esc(fmtTime(v.started_at))} · visit <span data-vstat data-remote="${vop ? "0" : "1"}">${visitStat(vop, !!sv)}</span></p></div>
    ${wrapped ? `<div class="card"><p>Wrapped up. ${wrapQueued ? "Your sharing choices are queued and will be sent after the captures." : "Shared items are with a reviewer."}</p></div>` : h`
    <div class="capture-console">
    <nav class="capture-keys" aria-label="Capture methods">
      ${jumpKey("capture-note", "Note", true, "note")}
      ${jumpKey("capture-photo", "Photo", false, "photo")}
      ${jumpKey("capture-voice", "Voice", false, "mic")}
    </nav>
    <div class="capture-readouts">
    <section class="card capture-panel" id="capture-note" tabindex="-1" aria-labelledby="capture-note-heading">
      <h2 id="capture-note-heading">Typed note</h2>
      <label for="note">Note (private until you choose to share it)</label><textarea id="note" placeholder="What did you find or do?"></textarea>
      <div class="row" style="margin-top:8px"><button id="addnote">${icon("save")}Save note</button></div></section>
    <section class="card capture-panel" id="capture-photo" tabindex="-1" aria-labelledby="capture-photo-heading">
      <h2 id="capture-photo-heading">Photo with caption</h2>
      <input id="photo" type="file" accept="image/*" capture="environment" class="file-hidden" tabindex="-1" aria-hidden="true">
      <button type="button" id="pickphoto" class="secondary bigbtn">${icon("photo")}Take or choose photo</button>
      <p id="photoname" class="small muted" role="status">No photo chosen yet.</p>
      <label for="caption">Caption</label><input id="caption" type="text" placeholder="What the photo shows">
      <div class="row" style="margin-top:8px"><button id="addphoto">Save photo</button></div></section>
    <section class="card capture-panel" id="capture-voice" tabindex="-1" aria-labelledby="capture-voice-heading">
      <h2 id="capture-voice-heading">Voice note</h2>
      <button id="ptt" class="ptt" aria-pressed="false">Hold to talk (or press to start/stop)</button>
      <p id="micmsg" class="small muted" role="status"></p>
      <label for="vtext">Transcript (typed by you)</label><textarea id="vtext" placeholder="Type what you said. Automatic transcription is optional and off by default."></textarea>
      <div class="row" style="margin-top:8px"><button id="addvoice" disabled>Save voice note</button><audio id="preview" controls hidden></audio></div></section>
    </div></div>`}
    ${reportCard(sv)}
    <section class="captured-log" aria-labelledby="captured-heading"><h2 id="captured-heading">Captured (${caps.length})</h2>
    ${caps.map((c) => h`<div class="card"><div class="row" style="justify-content:space-between"><span class="pill">${icon(captureIcon[c.kind] || "file")}${esc(c.kind)}</span><span data-cs="${esc(c.id)}" data-confirmed="${c.confirmed ? "1" : "0"}">${capStatus(ops, c.id, c.confirmed)}</span></div>
      <div class="private">${esc(c.text || "")}${c.caption ? `<br><i>${esc(c.caption)}</i>` : ""}</div>
      ${c.kind === "photo" && c.hasMedia ? `<img class="thumb" ${media(c)} alt="${esc(c.caption || "photo")}">` : ""}
      ${c.kind === "voice" ? (c.hasMedia ? h`<div class="row"><audio controls ${media(c)}></audio><button class="danger" data-delaudio="${esc(c.id)}">Delete recording</button></div><p class="small muted">Transcript: ${c.transcript_by === "typed" ? "typed by technician" : esc(c.transcript_by || "none")}</p>` : `<p class="small muted">Recording deleted.</p>`) : ""}
      ${shareState(c, vid, date, wrapped)}
    </div>`).join("") || `<p class="empty">Nothing captured yet.</p>`}</section>
    ${!wrapped ? `<div class="row screen-actions"><a class="btn" href="#/wrapup/${esc(vid)}">Wrap up: choose what to share</a></div>`
      : canShareMore ? `<div class="row"><a class="btn secondary" id="sharemore" href="#/wrapup/${esc(vid)}">Share more from this visit</a></div>` : ""}
    ${!sharedAny ? h`<div class="card danger-zone"><h2 style="margin-top:0">Discard this visit</h2>
      <p class="small muted">Nothing from this visit is waiting for review or approved, so you can still throw it away.</p>
      <button class="danger" id="discard-visit">Discard this visit</button></div>` : ""}`;
  for (const el of $main.querySelectorAll("[data-blob]")) {
    const c = caps.find((x) => x.id === el.dataset.blob);
    if (c?.blob) el.src = URL.createObjectURL(c.blob);
  }
  wireMedia();
  $main.querySelectorAll("[data-delaudio]").forEach((b) => (b.onclick = () => deleteAudio(b.dataset.delaudio, vid)));
  const dv = document.getElementById("discard-visit");
  if (dv) dv.onclick = () => discardVisit(ctx).catch((e) => toast(`Could not discard the visit: ${e.code || failMsg(e)}`));
  if (!wrapped) wireCapture(v, ctx.remote);
}

async function discardVisit(ctx) {
  const { v, caps, vop } = ctx, vid = v.id;
  const onServer = !vop || vop.status === "sent";   // an unsent visit op means the server has never seen it
  const n = caps.length, what = `${n} capture${n === 1 ? "" : "s"}`;
  const where = onServer ? "from the server and this device" : "from this device (it never reached the server)";
  if (!confirm(`Discard this visit? This deletes the visit and its ${what} ${where}. It cannot be undone.`)) return;
  if (canServer()) {
    try { await api(`/api/visits/${encodeURIComponent(vid)}`, { method: "DELETE" }); }
    catch (e) {
      if (e.code === "visit_has_shared_items") {
        const m = "This visit cannot be discarded: something from it is already waiting for review or approved.";
        banner(m); toast(m); await route(); return;
      }
      if (e.status !== 0 || onServer) throw e;
    }
  } else if (onServer) {
    const m = "Discarding a visit that is on the server needs a connection. Nothing was deleted.";
    banner(m); toast(m); return;
  }
  await box.removeVisit(me, vid);
  renderBar();
  toast("Visit discarded");
  location.hash = "#/loc/" + v.location_id;
}

async function addCapture(v, cap, remote = false) {
  const c = { id: box.newId("c"), owner: v.owner, visitId: v.id, created_at: new Date().toISOString(), transcript_by: "", ...cap };
  await box.saveCapture(me, c, remote);
  toast("Saved on this device");
  await route();
  sync();
}

async function downscale(file) {
  try {
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const cv = document.createElement("canvas");
    cv.width = Math.round(bmp.width * scale); cv.height = Math.round(bmp.height * scale);
    cv.getContext("2d").drawImage(bmp, 0, 0, cv.width, cv.height);
    return await new Promise((r) => cv.toBlob(r, "image/jpeg", 0.85));
  } catch { return file; }
}

// Microphone state of the visible visit screen (null elsewhere).
let micState = null;
function releaseMic() { if (micState) { micState.release(); micState = null; } }

// Run a capture handler; failures (e.g. storage quota) are shown, never swallowed.
function guarded(what, btn, fn) {
  return async () => {
    btn.disabled = true;
    try { await fn(); }
    catch (e) { toast(`${what} failed: ${failMsg(e)}`); }
    finally { btn.disabled = false; }
  };
}

function wireCapture(v, remote = false) {
  releaseMic();
  const add = document.getElementById("addnote"), addp = document.getElementById("addphoto");
  const photo = document.getElementById("photo"), pick = document.getElementById("pickphoto"), pname = document.getElementById("photoname");
  pick.onclick = () => photo.click();   // the real file input stays in the page (hidden) so the browser's own picker opens
  photo.onchange = () => { pname.textContent = photo.files[0] ? `Chosen: ${photo.files[0].name}` : "No photo chosen yet."; };
  add.onclick = guarded("Saving the note", add, async () => {
    const t = document.getElementById("note").value.trim();
    if (!t) return toast("Type a note first");
    await addCapture(v, { kind: "note", text: t }, remote);
  });
  addp.onclick = guarded("Saving the photo", addp, async () => {
    const f = document.getElementById("photo").files[0];
    if (!f) return toast("Choose or take a photo first");
    const blob = await downscale(f);
    await addCapture(v, { kind: "photo", text: "", caption: document.getElementById("caption").value.trim(), blob }, remote);
  });
  // Push-to-talk: recording only starts on an explicit press.
  const ptt = document.getElementById("ptt"), msg = document.getElementById("micmsg"), save = document.getElementById("addvoice");
  const idle = "Hold to talk (or press to start/stop)";
  let rec = null, chunks = [], audio = null, stream = null, starting = false, wantStop = false, dead = false;
  const freeMic = () => { stream?.getTracks().forEach((t) => t.stop()); stream = null; };
  micState = {
    busy: () => !!(rec || starting || audio),
    release() { dead = true; wantStop = true; if (rec) { rec.onstop = null; try { rec.state === "recording" && rec.stop(); } catch {} rec = null; } freeMic(); },
  };
  async function start() {
    if (rec || starting) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) { msg.textContent = "Recording is not available here (needs localhost or HTTPS). Type your note instead."; return; }
    starting = true; wantStop = false;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch { starting = false; if (!dead) msg.textContent = "Microphone permission was denied. Your typed note and photos still work."; return; }
    starting = false;
    if (dead || wantStop) {   // released (or the screen closed) before the microphone was ready: do not record
      freeMic();
      if (!dead) { ptt.classList.remove("rec"); ptt.setAttribute("aria-pressed", "false"); ptt.textContent = idle; msg.textContent = "Keep holding the button while you speak."; }
      return;
    }
    chunks = []; rec = new MediaRecorder(stream);
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
    rec.onstop = () => {
      if (dead) return;
      audio = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
      freeMic(); rec = null;
      const p = document.getElementById("preview"); p.src = URL.createObjectURL(audio); p.hidden = false;
      save.disabled = false; msg.textContent = `Recorded ${Math.round(audio.size / 1024)} KB. Replay it, type the transcript, then save.`;
      ptt.classList.remove("rec"); ptt.setAttribute("aria-pressed", "false"); ptt.textContent = idle;
    };
    rec.start(); ptt.classList.add("rec"); ptt.setAttribute("aria-pressed", "true"); ptt.textContent = "Recording… release or press to stop";
  }
  const stop = () => { if (starting) wantStop = true; else if (rec && rec.state === "recording") rec.stop(); };
  let held = false;
  const release = () => { if (held) { held = false; setTimeout(stop, 150); } };
  ptt.addEventListener("pointerdown", (e) => { held = true; try { ptt.setPointerCapture(e.pointerId); } catch {} start(); });
  ptt.addEventListener("pointerup", release);
  ptt.addEventListener("pointercancel", release);
  ptt.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); (rec || starting) ? stop() : start(); } });
  save.onclick = guarded("Saving the voice note", save, async () => {
    if (!audio) return;
    const t = document.getElementById("vtext").value.trim();
    await addCapture(v, { kind: "voice", text: t, blob: audio, transcript_by: t ? "typed" : "" }, remote);
  });
}

async function deleteAudio(cid, vid) {
  if (!confirm("Delete this private recording? The transcript stays.")) return;
  try {
    const c = await box.get("captures", cid);   // absent when the recording only exists on the server (another device)
    if (c) { c.blob = null; await box.put("captures", c); }   // removed from this device immediately
    const st = (await box.state(me)).items;
    const op = st.find((o) => o.kind === "capture" && o.captureId === cid);
    // Not yet uploaded (pending/blocked): it will now upload without the recording. Otherwise the server copy must go too.
    const remote = !c || !op || op.status === "sent" || op.status === "uploading";
    if (remote && !st.some((o) => o.kind === "media-delete" && o.captureId === cid && o.status !== "sent")) {
      await box.enqueue(me, { kind: "media-delete", visitId: vid, captureId: cid, remote: !st.some((o) => o.kind === "visit" && o.visitId === vid) });
      if (!online()) toast("Deleted here; the server copy will be removed when you are back online");
    }
  } catch (e) { toast(`Could not delete the recording: ${failMsg(e)}`); return; }
  route();
  sync();
}

async function viewWrapUp(vid, preselect) {
  const gate = renderGate();
  const ctx = await loadVisit(vid);
  if (ctx.readonly) throw new ApiError(404, { error: "not_found" });
  const { v, lv, sv, caps, vop, wrapped } = ctx;
  const date = sv?.date || sameDay(v.started_at);
  const { data: d } = await cachedGet(`loc|${v.location_id}`, `/api/locations/${v.location_id}`);
  if (gate()) return;
  const opt = (value, label, sel) => `<option value="${esc(value)}"${value === sel ? " selected" : ""}>${esc(label)}</option>`;
  const eqOpts = (sel) => opt("", "(no specific equipment)", sel) + d.equipment.map((e) => opt(e.id, `${e.label} · ${e.id} (${e.model})`, sel)).join("");
  const issueOpts = opt("", "(none)", "") + d.issues.map((i) => opt(i.id, i.label, "")).join("");
  const corrOpts = opt("", "(does not replace anything)", "") + d.current.map((s) => opt(s.sid, `${s.sid} · ${s.date} · ${(s.text || "").slice(0, 60)}…`, "")).join("");
  const editable = caps.filter((c) => !liveShare(c));
  const card = (c, i) => {
    const id = esc(c.id), kindNo = `${esc(c.kind)} ${i + 1}`;
    const priv = h`<div class="small muted private-label">${icon("lock")}Your private capture</div><div class="private">${esc(c.text || c.caption || "(no text)")}</div>
      ${c.kind === "photo" && c.hasMedia ? `<img class="thumb" ${c.blob ? `data-blob="${id}"` : `data-src="/api/captures/${id}/media"`} alt="${esc(c.caption)}">` : ""}`;
    if (liveShare(c)) {
      return h`<div class="card wcap locked" id="wrap-capture-${i}" tabindex="-1" data-locked="${id}"><div class="row" style="justify-content:space-between"><span class="pill">${kindNo}</span>
        <span class="pill ${c.share_status === "approved" ? "ok" : "warn"}">Already shared · ${c.share_status === "approved" ? "approved" : "waiting for review"}</span></div>
        <div class="share-grid"><div>${priv}</div><div><div class="small muted">Shared wording ${cite({ sid: c.sid, date })}</div><p>${esc(c.shared_text)}</p></div></div></div>`;
    }
    const on = preselect === c.id;
    const again = c.share_status === "rejected" ? "A reviewer did not approve the earlier wording. Edit it if needed, then share again."
      : c.share_status === "withdrawn" ? "You withdrew this earlier. Switch it on to share it again." : "";
    const wording = c.shared_text || (c.kind === "photo" ? c.caption : c.text) || "";
    return h`<fieldset class="card wcap ${on ? "on" : "off"}" id="wrap-capture-${i}" tabindex="-1" data-card="${id}"><legend class="pill">${kindNo}</legend>
      ${again ? `<p class="small status-q">${esc(again)}</p>` : ""}
      <div class="share-grid"><div class="wcap-src">${priv}</div>
      <div class="wcap-ctl">
        <label class="share-toggle"><input type="checkbox" class="switch" name="share" data-cid="${id}"${on ? " checked" : ""}><span class="st-text"><span class="st-main"></span><span class="st-hint"></span></span></label>
        <div class="wsel" ${on ? "" : "hidden"}>
          <label for="t-${id}">Shareable wording</label><textarea id="t-${id}" data-text="${id}">${esc(wording)}</textarea>
          ${c.kind === "photo" && c.hasMedia ? `<label class="check"><input type="checkbox" data-media="${id}"${c.media_shared ? " checked" : ""}> Share the photo too</label>` : ""}
          <details class="wdetails" data-details="${id}"${c.equipment_id ? " open" : ""}><summary>Details (optional)</summary>
            <label for="e-${id}">Equipment</label><select id="e-${id}" data-eq="${id}">${eqOpts(c.equipment_id || "")}</select>
            <label for="i-${id}">Issue</label><select id="i-${id}" data-issue="${id}">${issueOpts}</select>
            <label for="s-${id}">Corrects an earlier note here</label><select id="s-${id}" data-sup="${id}">${corrOpts}</select>
          </details>
        </div></div></div></fieldset>`;
  };
  $main.innerHTML = h`<div class="screen-head"><p class="small screen-back"><a href="#/visit/${esc(vid)}">${icon("back")}Back to visit</a></p>
    <h1>Wrap up · ${esc(v.location)}</h1>
    <p class="sub">Everything stays private unless you switch it to <b>Share</b>. Reviewers see only the shareable wording you write here, never your original note or recording.</p></div>
    ${wrapped ? `<p class="small status-q">This visit was already wrapped up. Switch on any note you want to share now; notes that are already shared are not changed.</p>` : ""}
    <form id="wf" class="wrapup-console">
      <div class="wrap-summary"><span id="wsum" class="wsum" role="status" aria-live="polite"></span></div>
      ${caps.length ? h`<nav class="wrap-index" aria-label="Captured items">${caps.map((c, i) =>
        jumpKey(`wrap-capture-${i}`, `${esc(c.kind)} ${i + 1}`, preselect ? c.id === preselect : i === 0, captureIcon[c.kind] || "file")).join("")}</nav>` : ""}
      <div class="wrap-readouts">${caps.map(card).join("") || `<p class="empty">No captures. You can still finish the visit.</p>`}</div>
      <p id="werr" class="status-b" role="alert"></p>
      <div class="wbar"><button type="submit">${icon("arrow-right")}Finish visit and send shared items for review</button></div></form>`;
  for (const el of $main.querySelectorAll("[data-blob]")) { const c = caps.find((x) => x.id === el.dataset.blob); if (c?.blob) el.src = URL.createObjectURL(c.blob); }
  wireMedia();
  const form = document.getElementById("wf");
  const paint = () => {
    let n = 0;
    form.querySelectorAll("[data-card]").forEach((cardEl) => {
      const sw = cardEl.querySelector("input[name=share]"), on = sw.checked;
      if (on) n++;
      cardEl.classList.toggle("on", on); cardEl.classList.toggle("off", !on);
      cardEl.querySelector(".wsel").hidden = !on;
      cardEl.querySelector(".st-main").textContent = on ? "Will be shared" : "Stays private";
      cardEl.querySelector(".st-hint").textContent = on ? "Tap to keep private" : "Tap to share";
    });
    const m = editable.length, locked = caps.length - m;
    document.getElementById("wsum").textContent = `Sharing ${n} of ${m} · ${m - n} stay private${locked ? ` · ${locked} already shared` : ""}`;
  };
  form.addEventListener("change", (e) => {
    if (e.target.name === "share" && e.target.checked) {   // reveal what the reader is about to fill in
      const det = form.querySelector(`[data-details="${e.target.dataset.cid}"]`);
      if (det && (det.querySelector("[data-eq]").value || det.querySelector("[data-issue]").value || det.querySelector("[data-sup]").value)) det.open = true;
    }
    paint();
  });
  paint();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button[type=submit]");
    if (btn.disabled) return;
    const items = [];
    for (const c of editable) {
      const share = form.querySelector(`[data-cid="${c.id}"]`).checked;
      const text = form.querySelector(`[data-text="${c.id}"]`).value.trim();
      if (share && !text) { document.getElementById("werr").textContent = "A shared item needs shareable wording. Write it or switch it to Keep private."; form.querySelector(`[data-text="${c.id}"]`).focus(); return; }
      items.push({ capture_id: c.id, share, text: share ? text : "", equipment_id: form.querySelector(`[data-eq="${c.id}"]`).value,
        issue_id: form.querySelector(`[data-issue="${c.id}"]`).value, supersedes: form.querySelector(`[data-sup="${c.id}"]`).value,
        share_media: !!form.querySelector(`[data-media="${c.id}"]`)?.checked });
    }
    btn.disabled = true;   // a second tap must not queue a second wrap-up
    try {
      document.getElementById("werr").textContent = "";
      const open = (await box.state(me)).items.find((o) => o.kind === "wrapup" && o.visitId === vid && (o.status === "pending" || o.status === "blocked"));
      if (open) {   // still waiting to be sent: fold this choice into it rather than queue a second one
        const ids = new Set(items.map((i) => i.capture_id));
        open.payload = { ...open.payload, items: [...(open.payload?.items || []).filter((i) => !ids.has(i.capture_id)), ...items] };
        open.status = "pending";
        await box.put("ops", open);
      } else await box.enqueue(me, { kind: "wrapup", visitId: vid, payload: { items }, remote: !vop });
      if (lv) { lv.status = "wrapped"; await box.put("visits", lv); }
    } catch (err) { btn.disabled = false; toast(`Could not save the wrap-up: ${failMsg(err)}`); return; }
    toast(online() ? "Sending for review" : "Saved. It will be sent when you are back online.");
    location.hash = "#/visit/" + vid;
    sync();
  };
}

async function viewOutbox() {
  const st = await box.state(me);
  const wait = (o) => (st.behind[o.id] ? ` ${st.behind[o.id]} more item${st.behind[o.id] > 1 ? "s are" : " is"} waiting behind it.` : "");
  $main.innerHTML = h`<div class="screen-head"><h1>This device's queue</h1><p class="sub">For ${esc(me.name)} only. Items are sent oldest first: visit, then its captures, then wrap-up.</p></div>
    <div class="queue-list">
    ${st.items.map((o) => h`<div class="card small queue-row"><div class="queue-state"><b>${esc(o.kind)}</b>
      <span class="${o.status === "sent" ? "status-s" : o.status === "blocked" ? "status-b" : "status-q"}">${icon(o.status === "sent" ? "check" : o.status === "blocked" ? "alert" : "queue")}${esc(o.status)}</span></div>
      <p class="small muted">${idTag(o.visitId)} · ${esc(fmtTime(o.createdAt))} ${o.lastError ? "· " + esc(o.lastError) : ""} ${o.attempts ? `· ${o.attempts} tries` : ""}</p>
      ${o.status === "blocked" ? h`<p class="status-b">The server did not accept this item (${esc(o.lastError || "unknown reason")}).${esc(wait(o))}</p>
        <div class="row"><button class="secondary" data-retry="${esc(o.id)}">Retry</button><button class="danger" data-discard="${esc(o.id)}">Discard</button></div>` : ""}</div>`).join("") || `<p class="empty">Empty.</p>`}</div>
    <div class="row screen-actions"><button id="sy">Sync now</button>${st.blocked ? `<button id="rb" class="secondary">Retry items needing attention</button>` : ""}</div>`;
  document.getElementById("sy").onclick = () => sync().then(viewOutbox);
  const rb = document.getElementById("rb"); if (rb) rb.onclick = () => box.retryBlocked(me).then(sync).then(viewOutbox);
  $main.querySelectorAll("[data-retry]").forEach((b) => (b.onclick = () => box.retry(me, b.dataset.retry).then(sync).then(viewOutbox)));
  $main.querySelectorAll("[data-discard]").forEach((b) => (b.onclick = async () => {
    try {
      const im = await box.impact(me, b.dataset.discard);
      if (!im) return viewOutbox();
      const files = im.files ? ` including ${im.files} photo/recording file${im.files > 1 ? "s" : ""}` : "";
      const what = im.kind === "visit" ? `Discard this visit? This permanently deletes the visit and its ${im.captures} capture${im.captures === 1 ? "" : "s"}${files}${im.wrapups ? " and its queued wrap-up" : ""} from this device.`
        : im.kind === "capture" ? `Discard this ${im.captureKind || "capture"}? This permanently deletes its text${im.files ? " and its photo/recording" : ""} from this device and removes it from the queued wrap-up.`
        : im.kind === "wrapup" ? `Discard this wrap-up? Your sharing choices are deleted from this device and the visit reopens so you can wrap it up again.`
        : `Discard this queued ${im.kind} item from this device?`;
      if (!confirm(`${what}\n\nIt never reached the server, so it cannot be recovered.`)) return;
      await box.discard(me, b.dataset.discard);
      toast("Discarded from this device");
    } catch (e) { toast(`Could not discard: ${failMsg(e)}`); }
    renderBar(); viewOutbox();
  }));
}

// --------------------------------------------------------------- review ---
// The drafted report body is one "- wording [SOURCE-ID]" line per shared note; list them beside the editor.
const reportSources = (body) => String(body || "").split("\n").map((l) => l.match(/^-\s*(.*?)\s*\[([A-Z]{1,4}-\d{2,3})\]\s*$/)).filter(Boolean).map((m) => ({ text: m[1], sid: m[2] }));
function retainReviewDrafts(previous, next) {
  const drafts = new Map(), changedReports = [];
  const focused = document.activeElement;
  const focusReview = focused === document.body || $main.contains(focused);
  const action = ["data-approve", "data-reject", "data-rep"].find((name) => focused?.hasAttribute(name));
  const actionValue = action && focused.getAttribute(action);
  const keep = (field) => {
    if (field && (field === focused || field.value !== field.defaultValue)) {
      drafts.set(field.id, { value: field.value, start: field.selectionStart,
        end: field.selectionEnd, direction: field.selectionDirection });
    }
  };
  const findings = new Map(previous.findings.map((f) => [f.fid, f.rev]));
  for (const f of next.findings) {
    if (findings.get(f.fid) !== f.rev) continue;
    keep(document.getElementById("ed-" + f.fid));
    keep(document.getElementById("no-" + f.fid));
  }
  const reports = new Map(previous.reports.map((r) => [r.id, r]));
  for (const r of next.reports) {
    const old = reports.get(r.id), field = document.getElementById("rb-" + r.id);
    if (!old || !field) continue;
    // A report version can be rebuilt in place as its source wording or citations change.
    if (old.version === r.version && old.body === r.body) keep(field);
    else if (field.value !== field.defaultValue) changedReports.push(r.id);
  }
  return () => {
    for (const [id, draft] of drafts) {
      const field = document.getElementById(id);
      field.value = draft.value;
      field.setSelectionRange(draft.start, draft.end, draft.direction);
    }
    for (const id of changedReports) {
      document.getElementById("rs-" + id).textContent =
        "The source evidence changed. Review the updated report before approving.";
    }
    if (focusReview) {
      const target = (focused?.id && document.getElementById(focused.id)) ||
        (action && $main.querySelector(`[${action}="${CSS.escape(actionValue)}"]:enabled`)) ||
        $main.querySelector("h1");
      target.focus();
    }
  };
}

async function viewReview(previous) {
  if (!me || me.role !== "reviewer") { $main.innerHTML = `<p>The review queue is for reviewers.</p>`; return; }
  const owner = box.ownerKey(me);
  const skip = renderGate();
  const onReview = () => !skip() && location.hash === "#/review" && me && box.ownerKey(me) === owner;
  const q = await api("/api/review/queue");
  if (!onReview() || (previous && !previous.isCurrent())) return;
  if (previous) {
    // A different tab can replace the cookie while this tab still has the old reviewer in memory.
    const current = await api("/api/me");
    if (!onReview() || !previous.isCurrent()) return;
    if (box.ownerKey(current) !== owner) { await identityChanged(); return; }
  }
  const restore = previous && retainReviewDrafts(previous.queue, q);
  $main.innerHTML = h`<div class="screen-head"><h1 tabindex="-1">Review queue</h1><p class="sub">Signed in as <b>${esc(me.name)}</b>. Only your approval changes the official brief, field page and report.</p></div>
    <section class="review-list"><h2>Pending findings (${q.findings.length})</h2>
    ${q.findings.map((f) => h`<div class="card rvcard" data-f="${esc(f.fid)}">
      <div class="row rv-head"><b><a href="#/loc/${esc(f.location_id)}">${esc(f.location)}</a> · ${esc(f.equipment || "general")}${f.model ? " (" + esc(f.model) + ")" : ""}</b><span class="pill warn">${esc(f.kind)}</span></div>
      <div class="rv-grid">
      <div class="rv-evidence">
        <p class="small muted">Source ${esc(f.sid)} · ${esc(f.date)} · ${esc(f.by)} · visit ${idTag(f.visit_id)} (${esc(f.purpose)})${f.issue ? " · issue: " + esc(f.issue) : ""}</p>
        <div class="small muted">Technician-authorized wording (source ${esc(f.sid)}):</div><blockquote class="review-quote">${esc(f.source_text)}</blockquote>
        ${f.has_media ? `<img class="thumb" data-src="/api/sources/${esc(f.sid)}/media" alt="Shared photo for ${esc(f.sid)}">` : ""}
        ${f.corrects_sid ? h`<div class="card conflict small"><b>Would replace ${esc(f.corrects_sid)} (${esc(f.corrects_date)})</b> in current advice:<div class="diff-old">${esc(f.corrects_text)}</div>The older note stays in history.</div>` : ""}
        ${f.supporting.length ? h`<div class="small review-support"><b>Supporting evidence elsewhere:</b> ${f.supporting.map((s) => h`${cite({ ...s, related: true })} ${esc(s.text)}`).join("<br>")}</div>` : ""}
      </div>
      <div class="rv-decide">
        <label for="ed-${esc(f.fid)}">Official wording (edit before approving if needed)</label><textarea id="ed-${esc(f.fid)}">${esc(f.text)}</textarea>
        <label for="no-${esc(f.fid)}">Review note</label><input id="no-${esc(f.fid)}" type="text" placeholder="Why (required to reject)">
        <div class="row review-actions"><button data-approve="${esc(f.fid)}" data-rev="${f.rev}">${icon("check")}Approve</button><button class="danger" data-reject="${esc(f.fid)}" data-rev="${f.rev}">Reject</button></div>
        <p class="small" role="status" id="st-${esc(f.fid)}"></p>
      </div></div></div>`).join("") || `<p class="empty">Nothing waiting.</p>`}</section>
    <section class="review-list"><h2>Draft visit reports (${q.reports.length})</h2>
    ${q.reports.map((r) => h`<div class="card rvcard" data-r="${esc(r.id)}"><div class="row rv-head"><b>${esc(r.location)}</b><span class="small muted">${esc(r.date)} · ${esc(r.by)}${r.version > 1 ? ` <span class="pill rel">Report v${esc(r.version)}</span>` : ""}</span></div>
      <div class="rv-grid">
      <div class="rv-evidence"><div class="small muted">Visit ${idTag(r.visit_id)} · this report is built from these shared notes:</div>
        <ul class="list">${reportSources(r.body).map((l) => h`<li class="line">${esc(l.text)} <a class="cite" href="#/source/${esc(l.sid)}">${esc(l.sid)}</a></li>`).join("") || `<li class="line empty">No shared notes listed.</li>`}</ul></div>
      <div class="rv-decide">
        <label for="rb-${esc(r.id)}">Report text</label><textarea id="rb-${esc(r.id)}">${esc(r.body)}</textarea>
        ${r.waiting ? `<p class="small status-q">${r.waiting} finding(s) from this visit still pending; decide them first.</p>` : ""}
        <div class="row"><button data-rep="${esc(r.id)}" ${r.waiting ? "disabled" : ""}>Approve report</button></div><p class="small" role="status" id="rs-${esc(r.id)}"></p>
      </div></div></div>`).join("") || `<p class="empty">No draft reports.</p>`}</section>`;
  wireMedia();
  restore?.();
  const heading = $main.querySelector("h1");
  const activeReview = () => onReview() && heading.isConnected;
  let timer, pending = 0, generation = 0, refreshDelay = 0;
  const runDecision = async (work) => {
    if (!activeReview()) return;
    clearTimeout(timer);
    pending++;
    generation++;
    try { await work(); }
    finally {
      pending--;
      if (pending === 0 && refreshDelay && activeReview()) {
        const latest = generation;
        const isCurrent = () => activeReview() && latest === generation;
        timer = setTimeout(async () => {
          if (!isCurrent()) return;
          try { await viewReview({ queue: q, isCurrent }); }
          catch (e) {
            if (!isCurrent()) return;
            if (e.code === "signed_out") showError(e);
            else if (e.code === "reviewers_only") await identityChanged();
            else banner("Could not refresh the review queue. Your draft edits are still here.");
          }
        }, refreshDelay);
      }
    }
  };
  const decide = (fid, decision, rev) => runDecision(async () => {
    const st = document.getElementById("st-" + fid);
    const note = document.getElementById("no-" + fid).value.trim();
    if (decision === "rejected" && !note) { st.textContent = "Add a short note explaining the rejection."; return; }
    try {
      const r = await api(`/api/review/findings/${fid}`, { method: "POST", json: { decision, rev: Number(rev), text: document.getElementById("ed-" + fid).value, note } });
      st.textContent = r.already ? `Already ${r.status} by ${r.by}; nothing changed.` : `${decision === "approved" ? "Approved" : "Rejected"}. ${r.page ? `Field page now version ${r.page.version}.` : ""}`;
      if (activeReview()) {
        $main.querySelectorAll(`[data-approve="${fid}"],[data-reject="${fid}"]`).forEach((b) => (b.disabled = true));
      }
      refreshDelay = 1400;
    } catch (e) {
      st.textContent = e.code === "already_decided" ? `Another reviewer (${e.body.by}) already decided this.` :
        e.code === "stale_revision" || e.code === "not_pending" ? "The technician changed or withdrew this since you opened it. Reloading." : `Could not save: ${e.code}`;
      if (e.status === 409) refreshDelay = 1600;
    }
  });
  $main.querySelectorAll("[data-approve]").forEach((b) => (b.onclick = () => decide(b.dataset.approve, "approved", b.dataset.rev)));
  $main.querySelectorAll("[data-reject]").forEach((b) => (b.onclick = () => decide(b.dataset.reject, "rejected", b.dataset.rev)));
  $main.querySelectorAll("[data-rep]").forEach((b) => (b.onclick = () => runDecision(async () => {
    const id = b.dataset.rep, st = document.getElementById("rs-" + id);
    try { const r = await api(`/api/review/reports/${id}`, { method: "POST", json: { decision: "approved", body: document.getElementById("rb-" + id).value } });
      st.textContent = r.already ? "Already approved." : "Report approved and published to the location timeline.";
      b.disabled = true;
      refreshDelay = 1400;
    } catch (e) { st.textContent = "Could not approve: " + e.code; }
  })));
}

// ------------------------------------------------------------------ boot ---
window.__decklog = { box, sync, get me() { return me; } }; // test hook
(async () => {
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  const ready = await loadIdentity();
  if (offlineIdentity && ready) banner(`Offline. Working as ${me.name} from this device's last sign-in; captures will sync when connected.`);
  await route();
  sync();
})();
