// staff.js: screens of the staff page (staff.html): kitchen, cashier, manager report, admin.
// ======================================================================================
// Screen 3: kitchen (FR-06 queue, FR-12 withdraw)
// ======================================================================================
let queueRequest = 0;
async function loadQueue(quiet = false) {
  const request = ++queueRequest;
  const r = await api("GET", "/kitchen/queue?all_dates=true", null, {quiet});
  if (request !== queueRequest) return;
  if (!r.ok) {
    if (!$("queueBox").hasChildNodes()) renderResults("queueBox", empty("Could not load orders. Use Refresh to try again."));
    return;
  }
  const groups = new Map();
  for (const order of r.data) {
    const slot = order.slot_start.slice(0, 16);
    if (!groups.has(slot)) groups.set(slot, []);
    groups.get(slot).push(order);
  }
  renderResults("queueBox", Array.from(groups, ([slot, orders]) => `
    <h3 class="slot-h">${esc(slot.replace("T", " · "))} <small>${orders.length} order${orders.length === 1 ? "" : "s"}</small></h3>
    <div class="stack">${orders.map((o) => `
      <article class="card ord">
        <div class="row"><strong>#${o.order_id}</strong>${badge(o.state)}</div>
        <ul>${o.items.map((i) => `<li>${esc(i.name)} &times; ${i.quantity}</li>`).join("")}</ul>
        ${o.state === "placed" ? actBtn("preparing", o.order_id, "Start preparing")
          : o.state === "preparing" ? actBtn("ready", o.order_id, "Mark ready") : ""}
      </article>`).join("")}</div>`).join("") || empty("No open orders."));
}
async function loadWithdraw() {
  const r = await api("GET", "/menu");   // kitchen role sees all items
  if (!r.ok) {
    if (!$("withdrawBox").hasChildNodes()) renderResults("withdrawBox", empty("Could not load menu items. Use Refresh to try again."));
    return;
  }
  renderResults("withdrawBox", r.data.map((i) => i.available
    ? actBtn("withdraw", i.id, "Withdraw " + i.name, "danger")
    : `<span class="tag">${esc(i.name)}: withdrawn</span>`).join("") || empty("No menu items."));
}
$("refreshKitchen").onclick = () => { loadQueue(); loadWithdraw(); };

// ======================================================================================
// Screen 4: cashier (FR-07 pickup, FR-13 top-up)
// ======================================================================================
bindForm("pickForm", async (form) => {
  const r = await api("POST", `/orders/${Number($("pickId").value)}/pickup`, { code: $("pickCode").value },
    { ok: "Order handed over." });
  if (r.ok) { form.reset(); $("pickId").focus(); }
});
bindForm("topForm", async (form) => {
  const email = $("topEmail").value.trim();
  const amount = Number($("topAmount").value);
  if (!confirm("Add " + jd(amount) + " to " + email + "?")) return;
  const r = await api("POST", "/wallet/topup", {customer_email: email, amount},
    {ok: (d) => "Wallet topped up. New balance: " + jd(d.balance)});
  if (r.ok) { form.reset(); $("topEmail").focus(); }
});

// ======================================================================================
// Screen 5: manager (FR-11 report, FR-02 menu and stock)
// ======================================================================================
let reportRequest = 0;
async function loadReport(quiet = false) {
  const input = $("reportDay");
  const request = ++reportRequest;
  if (input.value && !input.checkValidity()) {
    renderResults("reportBox", empty("Choose a valid pickup date."));
    return;
  }
  if (!quiet) renderResults("reportBox", empty("Loading report…"));
  const query = input.value ? "day=" + encodeURIComponent(input.value) : "latest=true";
  const r = await api("GET", "/reports/daily?" + query, null, {quiet});
  if (request !== reportRequest) return;
  if (!r.ok) {
    if (!quiet) renderResults("reportBox", empty("Could not load the report. Select Show report to try again."));
    return;
  }
  const d = r.data;
  if (!input.value) input.value = d.day;
  const tile = (l, v) => `<div class="tile"><span>${l}</span><strong>${v}</strong></div>`;
  renderResults("reportBox", `<div class="tiles">${tile("Orders", d.orders)}
    ${tile("Placed", d.by_state.placed?.orders ?? 0)}${tile("Preparing", d.by_state.preparing?.orders ?? 0)}
    ${tile("Ready", d.by_state.ready?.orders ?? 0)}${tile("Collected", d.collected)}
    ${tile("Uncollected", d.uncollected)}${tile("Cancelled", d.cancelled)}${tile("Revenue", jd(d.revenue))}</div>
    <h3>Top items</h3>` + (d.top_items.length
      ? `<ol class="report-items">${d.top_items.map((t) => `
        <li><div class="report-item"><span>${esc(t.name)}</span><strong>${t.quantity}</strong></div></li>
      `).join("")}</ol>`
      : empty("No orders with items on this pickup date.")));
}
$("reportBtn").onclick = () => loadReport();
$("reportDay").onchange = () => loadReport();

async function loadStock() {
  const r = await api("GET", "/menu");
  if (!r.ok) {
    if (!$("stockBox").hasChildNodes()) $("stockBox").innerHTML = empty("Could not load stock. Use Refresh to try again.");
    return;
  }
  $("stockBox").innerHTML = r.data.map(stockCard).join("") || empty("No menu items. Add one below.");
}

function stockCard(i) {
  return `
    <div class="card">
      <div class="row"><strong id="item-title-${i.id}">${esc(i.name)}</strong>
        ${i.available ? "" : '<span class="tag">withdrawn</span>' + actBtn("enable-item", i.id, "Re-enable item")}</div>
      <label>Name <input id="name-${i.id}" type="text" required value="${esc(i.name)}"></label>
      <label>Price in fils <input id="price-${i.id}" type="number" min="0" required value="${i.price}"></label>
      <label>Tags <input id="tags-${i.id}" type="text" value="${esc(i.tags)}"></label>
      ${actBtn("save-item", i.id, "Save details")}
      <div class="row">
        <label class="inline grow">Stock
          <input id="stock-${i.id}" class="stockIn" type="number" min="0" required value="${i.stock}"></label>
        ${actBtn("set-stock", i.id, "Save stock")}
      </div>
    </div>`;
}
$("refreshStock").onclick = loadStock;

function requiredName(input) {
  if (input.value.trim()) return input.reportValidity();
  toast("Enter an item name.", false);
  input.focus();
  return false;
}

bindForm("newForm", async (form) => {
  const name = $("newName");
  if (!requiredName(name)) return;
  const r = await api("POST", "/menu", {
    name: name.value.trim(), price: Number($("newPrice").value),
    stock: Number($("newStock").value), tags: $("newTags").value }, { ok: "Item added." });
  if (r.ok) {
    form.reset();
    const box = $("stockBox");
    box.querySelector(".hint")?.remove();
    box.insertAdjacentHTML("beforeend", stockCard(r.data));
    name.focus();
  }
});

// ======================================================================================
// Admin (FR-16 audit log, objective 3 manual job trigger)
// ======================================================================================
let auditRequest = 0;
async function loadAudit() {
  const request = ++auditRequest;
  const a = $("auditAction").value.trim();
  $("auditBox").innerHTML = empty("Loading the latest audit entries…");
  const r = await api("GET", "/audit?limit=100" + (a ? "&action=" + encodeURIComponent(a) : ""));
  if (request !== auditRequest) return;
  if (!r.ok) {
    $("auditBox").innerHTML = empty("Could not load audit entries. Select Load to try again.");
    return;
  }
  $("auditBox").innerHTML = r.data.length
    ? `<table><thead><tr><th scope="col">Time</th><th scope="col">Actor</th><th scope="col">Action</th><th scope="col">Target</th></tr></thead><tbody>` +
      // CHANGED: actor_id null = the system (scheduled job)
      r.data.map((e) => `<tr><td>${esc(e.timestamp.replace("T", " ").slice(0, 19))}</td><td>${e.actor_id ?? "system"}</td><td>${esc(e.action)}</td><td>${esc(e.target)}</td></tr>`).join("") +
      `</tbody></table>`
    : empty(a ? "No entries match this action." : "No audit entries.");
}
$("auditBtn").onclick = loadAudit;
$("auditAction").onkeydown = (event) => {
  if (event.key === "Enter") loadAudit();
};
$("jobBtn").onclick = (event) => whilePending(event.currentTarget, async () => {
  if (!confirm("Run the uncollected-orders job now?")) return;
  const r = await api("POST", "/admin/run-uncollected-job", null,
    {ok: (d) => d.marked_uncollected + " order(s) marked uncollected."});
  if (r.ok) await loadAudit();
});
