// customer.js: screens of the customer page (index.html): order, my orders, wallet, sign-up.
// ======================================================================================
// Screen 1: slots, menu, cart
// ======================================================================================
const pickupDay = $("pickupDay");
const slotBox = $("slotBox");
const slotStatus = $("slotStatus");
const sendOrder = $("send");
let selectedSlot = "";
let slotRequest = 0;
let placingOrder = false;

async function loadSlots() {
  const request = ++slotRequest;
  const day = pickupDay.value;
  const previous = selectedSlot;
  slotBox.replaceChildren();
  pickSlot("");
  slotStatus.textContent = day ? "Loading pickup times…" : "Choose a pickup date.";
  if (!day) return;
  const r = await api("GET", "/slots?day=" + encodeURIComponent(day));
  if (request !== slotRequest) return;
  if (!r.ok) {
    slotStatus.textContent = "Pickup times could not load. Use Refresh to try again.";
    return;
  }
  const available = r.data.filter((s) => s.bookable);
  slotStatus.textContent = available.length ? "" : "No pickup times are available on this date. Choose another date.";
  // Each slot is a button with a fill bar = how full it is (20 orders max, FR-03)
  slotBox.innerHTML = r.data.map((s) => {
    const pct = Math.round((s.taken / s.capacity) * 100);
    return `<button type="button" class="slot" data-action="pick-slot" data-id="${esc(s.slot_start)}" data-bookable="${s.bookable}"
        aria-pressed="false" ${s.bookable ? "" : "disabled"}>
        <b>${hhmm(s.slot_start)}</b><small>${s.bookable ? s.remaining + " left" : "closed"}</small>
        <i class="fill"><u style="width:${pct}%"></u></i></button>`;
  }).join("");
  if (available.some((s) => s.slot_start === previous)) pickSlot(previous);
}
// Highlight the slot button that matches the selected time
function pickSlot(slot) {
  selectedSlot = slot;
  slotBox.querySelectorAll(".slot").forEach((b) => {
    const on = b.dataset.id === selectedSlot;
    b.classList.toggle("sel", on);
    b.setAttribute("aria-pressed", String(on));
  });
  $("pickupSummary").textContent = slot ? "Pickup: " + slot.slice(0, 10) + " at " + hhmm(slot) : "Choose a pickup time.";
  renderCart();
}
pickupDay.addEventListener("change", loadSlots);

async function loadMenu() {
  const r = await api("GET", "/menu");
  if (!r.ok) {
    if (!$("menuBox").hasChildNodes()) $("menuBox").innerHTML = empty("Could not load the menu. Use Refresh to try again.");
    return;
  }
  menuCache = {};
  r.data.forEach((i) => (menuCache[i.id] = i));
  $("menuBox").innerHTML = r.data.map((i) => `
    <article class="card dish">
      <h3 id="dish-${i.id}">${esc(i.name)}</h3>
      <p class="price">${jd(i.price)}</p>
      <p class="tags">${i.tags.split(",").filter(Boolean).map((t) => `<span class="tag">${esc(t.trim())}</span>`).join("")}</p>
      <p class="stock${i.stock <= 5 ? " low" : ""}">${i.stock <= 5 ? "Only " + i.stock + " left" : i.stock + " left"}</p>
      <button type="button" class="wide" data-action="add-item" data-id="${i.id}" id="add-${i.id}" aria-labelledby="add-${i.id} dish-${i.id}">Add to order <span data-count="${i.id}"></span></button>
    </article>`).join("") || empty("No items are available right now.");
  renderCart();
}
$("refreshMenu").onclick = () => { loadMenu(); loadSlots(); };

// ---- order lines ----
// Adding an item that is already in the cart raises its quantity (max 5 per line,
// DB CHECK qty_1_to_5) instead of a new row.
function addLine(itemId = "", qty = 1) {
  if (cartQuantity() + qty > MAX_ITEMS) { toast("An order can contain at most 5 items total.", false); return; }
  const same = [...linesDiv.children].find((r) => r.querySelector(".item").value === String(itemId));
  if (itemId !== "" && same) {
    const q = same.querySelector(".qty");
    q.value = Math.min(5, Number(q.value) + qty);
    renderCart();
    return;
  }
  if (linesDiv.children.length >= MAX_ITEMS) { toast("An order can hold at most 5 items.", false); return; }
  const name = menuCache[itemId] ? menuCache[itemId].name : "Item " + itemId;
  const row = document.createElement("div");
  row.className = "line";
  row.innerHTML = `
    <input class="item" type="hidden" value="${esc(itemId)}">
    <span class="nm">${esc(name)}</span>
    <span class="step">
      <button type="button" class="dec ghost" aria-label="Fewer ${esc(name)}">&minus;</button>
      <input class="qty" type="number" inputmode="numeric" min="1" max="5" value="${qty}" aria-label="Quantity of ${esc(name)}">
      <button type="button" class="inc ghost" aria-label="More ${esc(name)}">+</button>
    </span>
    <button type="button" class="remove" aria-label="Remove ${esc(name)}">&times;</button>`;
  const q = row.querySelector(".qty");
  row.querySelector(".dec").onclick = () => { q.value = Math.max(1, Number(q.value) - 1); renderCart(); };
  row.querySelector(".inc").onclick = () => {
    if (cartQuantity() >= MAX_ITEMS) { toast("An order can contain at most 5 items total.", false); return; }
    q.value = Math.min(MAX_ITEMS, Number(q.value) + 1); renderCart();
  };
  q.oninput = renderCart;
  row.querySelector(".remove").onclick = () => {
    const nextRow = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    renderCart();
    const target = nextRow?.querySelector(".qty") || $("add-" + itemId) || $("refreshMenu");
    target.focus();
  };
  linesDiv.appendChild(row);
  renderCart();
}

// recompute total, enable/disable the order button, update the badges on the menu cards
function cartQuantity() {
  return [...linesDiv.children].reduce((n, row) => n + (Number(row.querySelector(".qty").value) || 0), 0);
}
function renderCart() {
  let total = 0, count = 0, invalid = false;
  const inCart = {};
  [...linesDiv.children].forEach((row) => {
    const id = row.querySelector(".item").value;
    const q = Number(row.querySelector(".qty").value) || 0;
    if (!Number.isInteger(q) || q < 1 || q > MAX_ITEMS || !menuCache[id] || q > menuCache[id].stock) invalid = true;
    if (menuCache[id]) total += menuCache[id].price * q;
    count += q;
    inCart[id] = q;
  });
  const none = linesDiv.children.length === 0;
  $("total").textContent = jd(total);
  $("barTotal").textContent = jd(total);
  $("barText").textContent = count + (count === 1 ? " item" : " items");
  $("empty").hidden = !none;
  const short = !!me && total > me.balance;   // the wallet cannot cover this order
  $("short").hidden = !short;
  $("cartLimit").hidden = count <= MAX_ITEMS && !invalid;
  sendOrder.disabled = placingOrder || !selectedSlot || none || short || isBlocked() || count > MAX_ITEMS || invalid;
  document.querySelectorAll('[data-action="add-item"]').forEach((button) => {
    const id = button.dataset.id;
    const quantity = inCart[id] || 0;
    button.querySelector("[data-count]").textContent = quantity ? "(" + quantity + ")" : "";
    button.disabled = placingOrder || count >= MAX_ITEMS || quantity >= menuCache[id].stock;
  });
  for (const row of linesDiv.children) {
    const id = row.querySelector(".item").value;
    const quantity = inCart[id];
    row.querySelector(".qty").disabled = placingOrder;
    row.querySelector(".remove").disabled = placingOrder;
    row.querySelector(".dec").disabled = placingOrder || quantity <= 1;
    row.querySelector(".inc").disabled = placingOrder || count >= MAX_ITEMS ||
      !menuCache[id] || quantity >= menuCache[id].stock;
  }
  pickupDay.disabled = placingOrder;
  $("refreshMenu").disabled = placingOrder;
  slotBox.querySelectorAll(".slot").forEach((button) => {
    button.disabled = placingOrder || button.dataset.bookable === "false";
  });
}

function defaultPickupDay() {
  const day = new Date();
  const lastBooking = new Date(day);
  lastBooking.setHours(14, 25, 0, 0); // 20 minutes before the 14:45 slot
  if (day > lastBooking) day.setDate(day.getDate() + 1);
  while ([5, 6].includes(day.getDay())) day.setDate(day.getDate() + 1);
  const local = new Date(day.getTime() - day.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}
pickupDay.value = defaultPickupDay();

// ---- send the request ----
sendOrder.onclick = async () => {
  if (sendOrder.disabled) return;
  // Build the body exactly as OrderIn expects: { slot_start, lines: [{item_id, quantity}] }
  const lines = [...linesDiv.children].map((row) => ({
    item_id: Number(row.querySelector(".item").value),
    quantity: Number(row.querySelector(".qty").value),
  }));
  const body = {
    slot_start: selectedSlot,
    lines: lines,
  };
  placingOrder = true;
  sendOrder.textContent = "Placing order…";
  renderCart();
  try {
    const r = await api("POST", "/orders", body, {
      ok: (d) => `Order #${d.order_id} placed. Total ${jd(d.total)}. Your pickup code appears in My orders when it is ready.`,
    });
    if (r.ok) {
      linesDiv.replaceChildren();
      await Promise.all([refreshMe(), loadMenu(), loadSlots()]);
    } else if (r.status >= 400) {
      await Promise.all([loadMenu(), loadSlots()]);
    }
  } finally {
    placingOrder = false;
    sendOrder.textContent = "Place order";
    renderCart();
  }
};

// ======================================================================================
// Screen 2: my orders (FR-05 cancel, FR-06 pickup code)
// ======================================================================================
// FR-06: persistent customer-facing notice derived from committed ready orders.
async function loadReadyNotices() {
  const r = await api("GET", "/notifications/ready", null, {quiet: true});
  if (!r.ok) return;
  const box = $("readyNotice");
  const message = r.data.map(o => "Order #" + o.order_id + " is ready. Pickup code: " + o.pickup_code + ".").join(" ");
  if (box.textContent !== message) {
    box.textContent = message;
    $("readyAnnouncement").textContent = message;
  }
  box.hidden = !message;
}
const STEPS = ["placed", "preparing", "ready", "collected"];
let ordersRequest = 0;
async function loadMine(quiet = false) {
  const request = ++ordersRequest;
  const r = await api("GET", "/orders/mine", null, {quiet});
  if (request !== ordersRequest) return;
  if (!r.ok) {
    if (!$("mineBox").hasChildNodes()) renderResults("mineBox", empty("Could not load your orders. Use Refresh to try again."));
    return;
  }
  renderResults("mineBox", r.data.map((o) => {
    const idx = STEPS.indexOf(o.state);   // -1 for cancelled / uncollected
    return `<article class="card ord">
      <div class="row"><strong>Order #${o.order_id}</strong>${badge(o.state)}</div>
      <p>${esc(o.slot_start.replace("T", " ").slice(0, 16))} &middot; ${jd(o.total)}</p>
      ${idx >= 0 ? `<ol class="progress">${STEPS.map((s, i) =>
        `<li class="${i <= idx ? "on" : ""}" ${i === idx ? 'aria-current="step"' : ""}>${s}</li>`).join("")}</ol>` : ""}
      ${o.pickup_code ? `<p class="code-l">Pickup code</p><p class="code">${esc(o.pickup_code)}</p>` : ""}
      ${o.state === "placed"
        ? (new Date(o.slot_start) - Date.now() >= 15 * 60 * 1000          // CHANGED: same 15-minute rule as the server
            ? actBtn("cancel", o.order_id, "Cancel order", "danger")
            : '<p class="hint">Cancellation closed (15 minutes before the slot).</p>')
        : ""}
    </article>`;
  }).join("") || empty("You have no orders yet."));
}
$("refreshMine").onclick = () => loadMine();


// ======================================================================================
// wallet screen (balance + last 30 ledger rows from GET /wallet/history)
// ======================================================================================
const TX_LABELS = {topup: "Top-up", payment: "Order payment", refund: "Refund"};
let walletRequest = 0;
async function loadWallet() {
  const request = ++walletRequest;
  const r = await api("GET", "/wallet/history");
  if (request !== walletRequest) return;
  if (!r.ok) {
    if (!$("walletBox").hasChildNodes()) renderResults("walletBox", empty("Could not load wallet history. Use Refresh to try again."));
    return;
  }
  renderResults("walletBox",
    `<div class="tile"><span>Balance</span><strong>${jd(r.data.balance)}</strong></div>` +
    (r.data.transactions.length
      ? `<ul class="tx">${r.data.transactions.map((t) => `<li>
          <span>${esc(t.reference === "signup" ? "Opening balance" : TX_LABELS[t.kind] ?? t.kind)}<small>${esc(t.time.replace("T", " ").slice(0, 16))}</small></span>
          <strong>${t.amount > 0 ? "+" : ""}${jd(t.amount)}</strong></li>`).join("")}</ul>`
      : empty("No transactions yet.")));
}
$("refreshWallet").onclick = loadWallet;

// ======================================================================================
