// ======================================================================================
// common.js: loaded by BOTH pages (index.html = customers, staff.html = chefs and staff).
// Holds the request helper, sign-in, tabs and the click handler. Screens live in
// customer.js and staff.js.
// ======================================================================================
// ---- element references (an element is null on the page that does not have it) ----
const linesDiv = document.getElementById("lines");
const statusDiv = document.getElementById("status");
const output = document.getElementById("output");

const MAX_ITEMS = 5; // maximum total quantity, enforced by the server
const PAGE = document.body.dataset.page; // "customer" or "staff" (set on <body> of each page)

// ======================================================================================
// Helpers shared by every screen
// ======================================================================================
const $ = (id) => document.getElementById(id);

// Escape database text before it goes into innerHTML (OWASP A03 injection, NFR-04)
function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// Money is stored in fils; show JD with 3 decimals (1 JD = 1000 fils)
const jd = (fils) => (fils / 1000).toFixed(3) + " JD";

let menuCache = {};   // item id -> item, so the cart can show names and compute the total
let activeTab = "";   // which tab is open (used by the auto-refresh timer)
let toastTimer;

// toast = short message in the corner; errors are explained in plain words
function toast(msg, ok) {
  statusDiv.textContent = msg;
  statusDiv.className = "show " + (ok ? "ok" : "err");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (statusDiv.className = ""), 6000);
}

// ONE function that sends every request. opts.ok = success message (text or function(data)).
// GET requests stay silent on success (no "Done." toast every time a list loads).
async function api(method, path, body, opts = {}) {
  try {
    const res = await fetch(path, {
      method: method,
      headers: { "Content-Type": "application/json", "X-CafeQuick-Request": "1" },
      credentials: "same-origin",
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({})); // error responses are JSON too
    // Never copy wallet data, e-mail or pickup codes into a diagnostic panel.
    output.textContent = method + " " + path.split("?")[0] + " -> HTTP " + res.status;
    if (!res.ok) {
      if (res.status === 401 && me) { location.reload(); }
      const d = data.detail;   // FastAPI: string, or a list for 422 validation errors
      if (!opts.quiet) toast(Array.isArray(d) ? d.map((x) => x.msg).join("; ") : d || "Request failed (HTTP " + res.status + ")", false);
    } else if (method !== "GET") {
      toast(typeof opts.ok === "function" ? opts.ok(data) : opts.ok || "Done.", true);
    }
    return { ok: res.ok, status: res.status, data: data };
  } catch (err) {
    // Network error or CORS block (backend must allow this page's origin)
    if (!opts.quiet) toast("Cannot reach CafeQuick. Check your connection and try again.", false);
    output.textContent = String(err);
    return { ok: false, status: 0, data: null };
  }
}

// Order state is shown as text, not colour only (WCAG 1.4.1)
const badge = (state) => `<span class="badge s-${esc(state)}">${esc(state)}</span>`;
const hhmm = (iso) => iso.slice(11, 16);
const actBtn = (action, id, label, cls = "") =>
  `<button type="button" class="small ${cls}" data-action="${action}" data-id="${esc(id)}">${esc(label)}</button>`;
const empty = (text) => `<p class="hint">${esc(text)}</p>`;

const rendered = new WeakMap();
function renderResults(id, html) {
  const box = $(id);
  if (rendered.get(box) === html) return;
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset : null;
  box.innerHTML = html;
  rendered.set(box, html);
  if (focused?.action) {
    const replacement = [...box.querySelectorAll("[data-action]")].find((button) =>
      button.dataset.action === focused.action && button.dataset.id === focused.id);
    (replacement || box).focus({preventScroll: true});
  }
}

async function whilePending(button, action) {
  if (button.disabled) return;
  button.disabled = true;
  try {
    return await action();
  } finally {
    button.disabled = false;
  }
}

function bindForm(id, submit) {
  const form = $(id);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    whilePending(event.submitter || form.querySelector("button"), () => submit(form));
  });
}


// ======================================================================================
// FR-01: OIDC is handled by the backend; /me reads the signed session.
let me = null; // { id, name, email, role, balance, blocked_until, strikes_30d } after sign-in

// NEW: true while the 3-strikes block (FR-09) is running
const isBlocked = () => !!me && !!me.blocked_until && new Date(me.blocked_until) > new Date();

function renderHeader() {
  $("roleInfo").textContent = me.name + " (" + me.role + ")";
  if ($("balance")) $("balance").textContent = "Wallet " + jd(me.balance);
  // NEW: strike / block banner (exists only on the customer page)
  if ($("blockNote")) {
    const n = me.strikes_30d || 0;
    $("blockNote").hidden = !(isBlocked() || n > 0);
    $("blockNote").textContent = (isBlocked()
      ? "Ordering is blocked until " + me.blocked_until.replace("T", " ").slice(0, 16) + ". "
      : "") + "Strikes in the last 30 days: " + n + " of 3.";
  }
}
// Re-read the balance (after ordering, cancelling...) and redraw what depends on it
let profileRequest = 0;
async function refreshMe(quiet = false) {
  const request = ++profileRequest;
  const r = await api("GET", "/me", null, {quiet});
  if (request !== profileRequest) return;
  if (!r.ok) return;
  me = r.data;
  renderHeader();
  if (linesDiv) renderCart(); // customer page only: the order button depends on the balance
}
async function restoreSession() {
  const r = await api("GET", "/me", null, {quiet: true});
  if (!r.ok) {
    if (r.status !== 401) {
      $("sessionNote").textContent = "Could not check your session. Reload the page to try again.";
      $("sessionNote").hidden = false;
    }
    return;
  }
  $("sessionNote").hidden = true;
  const isCustomer = r.data.role === "customer";
  if ((PAGE === "customer") !== isCustomer) {
    location.replace(isCustomer ? "/index.html" : "/staff.html");
    return;
  }
  me = r.data;
  $("auth").hidden = true; $("app").hidden = false; $("who").hidden = false;
  renderHeader();
  buildTabs();
  if (isCustomer) loadReadyNotices();
}
async function signOut() {
  const r = await api("POST", "/auth/logout");
  if (r.ok) location.reload();
}
$("inForm").onsubmit = (e) => { e.preventDefault(); location.assign("/auth/login"); };
$("signOut").onclick = (event) => whilePending(event.currentTarget, signOut);

if ($("demoAccounts")) {
  fetch("/auth/options").then((response) => response.json()).then((options) => {
    if (options.demo) {
      $("inForm").hidden = true;
      $("otherPage").hidden = true;
      $("signOut").textContent = "Switch account";
      const accounts = $("demoAccounts");
      accounts.innerHTML = `
        <h2>CafeQuick demo</h2>
        <p class="hint">Choose an account to start. Each demo wallet starts with 50 JD.</p>
        <button type="button" class="wide" data-role="customer">Enter as customer</button>
        <h3>Staff accounts</h3>
        <div class="seg">
          <button type="button" class="ghost" data-role="kitchen">Kitchen</button>
          <button type="button" class="ghost" data-role="cashier">Cashier</button>
          <button type="button" class="ghost" data-role="manager">Manager</button>
          <button type="button" class="ghost" data-role="admin">Admin</button>
        </div>`;
      accounts.hidden = false;
      const buttons = accounts.querySelectorAll("button");
      for (const button of buttons) {
        button.addEventListener("click", async () => {
          buttons.forEach((control) => { control.disabled = true; });
          try {
            const result = await api("POST", "/auth/demo/" + button.dataset.role);
            if (result.ok) await restoreSession();
          } finally {
            buttons.forEach((control) => { control.disabled = false; });
          }
        });
      }
    } else if (options.oidc_signup && $("hostedSignup")) {
      $("signinHint").textContent = "Sign in with your CafeQuick account or create a new one.";
      $("oidcLogin").textContent = "Sign in";
      $("hostedSignup").hidden = false;
    }
  }).catch(() => {});
}
if ($("localAccounts")) {
  fetch("/auth/local").then((response) => {
    $("localAccounts").hidden = !response.ok;
  }).catch(() => {});
  for (const [id, action] of [["localLogin", "login"], ["localRegister", "register"]]) {
    bindForm(id, async (form) => {
      const body = Object.fromEntries(new FormData(form));
      const result = await api("POST", "/auth/local/" + action, body);
      if (result.ok) {
        form.reset();
        await restoreSession();
      }
    });
  }
}

// ======================================================================================
// Tabs: each role sees only its own screens; the backend still enforces roles with 403 (NFR-03)
// ======================================================================================
const TABS = [
  { id: "order",   label: "Order",     role: "customer", load: () => { loadMenu(); loadSlots(); } },
  { id: "mine",    label: "My orders", role: "customer", load: () => loadMine() },
  { id: "wallet",  label: "Wallet",    role: "customer", load: () => loadWallet() },
  { id: "kitchen", label: "Kitchen",   role: "kitchen",  load: () => { loadQueue(); loadWithdraw(); } },
  { id: "cashier", label: "Cashier",   role: "cashier",  load: () => {} },
  { id: "report",  label: "Report",    role: "manager",  load: () => { loadReport(); loadStock(); } },
  { id: "admin",   label: "Admin",     role: "admin",    load: () => loadAudit() },
];

function showTab(id) {
  activeTab = id;
  TABS.forEach((t) => {
    const p = $("tab-" + t.id);          // null on the page that does not have this screen
    if (p) p.hidden = t.id !== id;
    const b = $("t-" + t.id);
    if (b) { b.setAttribute("aria-selected", String(t.id === id)); b.tabIndex = t.id === id ? 0 : -1; }
  });
  TABS.find((t) => t.id === id).load();
}
function buildTabs() {
  const mine = TABS.filter((t) => t.role === me.role);
  $("tabs").innerHTML = mine
    .map((t) => `<button type="button" role="tab" id="t-${t.id}" aria-controls="tab-${t.id}" aria-selected="false" data-tab="${t.id}">${esc(t.label)}</button>`)
    .join("");
  showTab(mine[0].id);
}
$("tabs").addEventListener("keydown", (e) => {
  const tabs = [...$("tabs").querySelectorAll('[role="tab"]')];
  const index = tabs.indexOf(document.activeElement);
  if (index < 0 || !["ArrowLeft","ArrowRight","Home","End"].includes(e.key)) return;
  e.preventDefault();
  const next = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 :
    (index + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  showTab(tabs[next].dataset.tab);
  tabs[next].focus();
});
$("tabs").addEventListener("click", (e) => {
  const b = e.target.closest("[data-tab]");
  if (b && b.dataset.tab !== activeTab) showTab(b.dataset.tab);
});
$("skip").onclick = (event) => {
  event.preventDefault();
  (me ? $("content") : $("auth")).focus();
};

// Customer "My orders" and the kitchen queue refresh themselves every 15 s
setInterval(() => {
  if (document.hidden || !me) return;
  if (me.role === "customer") {
    loadReadyNotices();
    refreshMe(true);
    if (activeTab === "mine") loadMine(true);
  }
  if (activeTab === "kitchen") loadQueue(true);
}, 15000);

// ======================================================================================
// ONE click listener for every button created by the render functions (event delegation)
// ======================================================================================
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-action]");
  if (!b) return;
  const id = b.dataset.id;
  if (b.dataset.action === "add-item") { addLine(id, 1); return; }
  if (b.dataset.action === "pick-slot") { pickSlot(id); return; }
  await whilePending(b, async () => {
    switch (b.dataset.action) {
      case "cancel":
        if (!confirm("Cancel order #" + id + "?")) return;
        if ((await api("POST", `/orders/${id}/cancel`, null, { ok: (d) => "Order cancelled. Refunded " + jd(d.refunded) })).ok) await Promise.all([loadMine(), refreshMe(), loadReadyNotices()]);
        break;
      case "preparing":
      case "ready":
        if ((await api("POST", `/orders/${id}/${b.dataset.action}`, null, { ok: "Order #" + id + " is now " + (b.dataset.action) + "." })).ok) await loadQueue();
        break;
      case "withdraw":
        if (!confirm("Withdraw this item? Affected orders may be cancelled and refunded.")) return;
        if ((await api("POST", `/menu/${id}/withdraw`, null, { ok: (d) => "Item withdrawn. " + d.cancelled_orders.length + " order(s) refunded." })).ok) await Promise.all([loadWithdraw(), loadQueue()]);
        break;
      case "set-stock": {
        const stock = $("stock-" + id);
        if (!stock.reportValidity()) return;
        await api("PUT", `/menu/${id}/stock`, { stock: Number(stock.value) }, { ok: "Stock saved." });
        break;
      }
      case "save-item": {
        const name = $("name-" + id);
        const price = $("price-" + id);
        if (!requiredName(name) || !price.reportValidity()) return;
        const r = await api("PUT", `/menu/${id}`, { name: name.value.trim(), price: Number(price.value),
          tags: $("tags-" + id).value }, { ok: "Item saved." });
        if (r.ok) $("item-title-" + id).textContent = r.data.name;
        break;
      }
      case "enable-item":
        if ((await api("PUT", `/menu/${id}`, { available: true }, { ok: "Item is available again." })).ok) {
          b.parentElement?.querySelector(".tag")?.remove();
          b.remove();
          $("stock-" + id).focus();
        }
        break;
    }
  });
});


// Come back signed in after a page reload
restoreSession();
