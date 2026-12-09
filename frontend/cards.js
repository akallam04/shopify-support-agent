const ORDER_STEPS = ["Placed", "Shipped", "Delivered"];
const EMAIL_IN_TEXT = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const ICONS = {
  truck: '<path d="M3 6.5h11v9.5H3zM14 9.5h4l3 3.2V16h-7" /><circle cx="7" cy="17.5" r="1.8" /><circle cx="17" cy="17.5" r="1.8" />',
  plus: '<path d="M12 5v14M5 12h14" />',
  check: '<path d="M5 12.5l4.2 4.2L19 7" />',
};

let catalog = null;
let catalogLoad = null;

function loadCatalog() {
  if (!catalogLoad) {
    catalogLoad = fetch("./data/products.json")
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`products ${res.status}`))))
      .then((list) => {
        catalog = list;
        return list;
      })
      .catch(() => {
        catalogLoad = null;
        return null;
      });
  }
  return catalogLoad;
}

function findProduct(key, value) {
  return (catalog || []).find((p) => p[key] === value) || null;
}

function artSvg(markup) {
  const span = document.createElement("span");
  span.innerHTML = `<svg viewBox="0 0 200 124" aria-hidden="true"><g fill="none" stroke-width="3.2" stroke-linejoin="round" stroke-linecap="round">${markup || ""}</g></svg>`;
  return span.firstChild;
}

function lastLookup(data) {
  const calls = (data.trace?.tools || []).filter((t) => t.name === "get_order_status" && t.result && typeof t.result === "object" && t.result.found);
  return calls.length ? calls[calls.length - 1].result : null;
}

function orderStatus(r) {
  if (r.cancelled) return { label: "Cancelled", tone: "closed", at: 0 };
  if (r.delivered_on) return { label: "Delivered", tone: "done", at: 2 };
  if (r.fulfillment_status === "FULFILLED" || /^shipped/i.test(r.shipping || "")) return { label: "Shipped", tone: "moving", at: 1 };
  if ((r.financial_status || "").toUpperCase() === "PENDING") return { label: "Payment pending", tone: "waiting", at: 0 };
  return { label: "Not shipped yet", tone: "open", at: 0 };
}

function shortDate(text) {
  return (text || "").split(", ").slice(0, 2).join(", ");
}

function canChange(r) {
  return /^yes/i.test(r.eligibility?.cancel_or_change_address || "");
}

function returnable(r) {
  return (r.eligibility?.returns || []).filter((item) => /^yes/i.test(item.can_return || ""));
}

function orderSteps(r, status) {
  const dates = [shortDate(r.placed), "", r.delivered_on || ""];
  const list = el("ol", { class: "order-steps" });
  ORDER_STEPS.forEach((name, i) => {
    const reached = !r.cancelled && i <= status.at;
    const attrs = { class: `order-steps__step${reached ? " is-done" : ""}${!r.cancelled && i === status.at ? " is-now" : ""}` };
    if (!r.cancelled && i === status.at) attrs["aria-current"] = "step";
    list.append(
      el("li", attrs, [
        el("span", { class: "order-steps__dot", "aria-hidden": "true" }),
        el("span", { class: "order-steps__name", text: name }),
        dates[i] && reached ? el("span", { class: "order-steps__date", text: dates[i] }) : null,
      ]),
    );
  });
  return list;
}

function buildOrderCard(r) {
  const status = orderStatus(r);
  const titleId = `order-${++railCount}`;
  const track = (r.tracking || []).find((t) => t.url);
  const items = el(
    "ul",
    { class: "order-items" },
    (r.items || []).map((item) =>
      el("li", { class: "order-items__row" }, [
        el("span", { class: "thumb" }, artSvg(findProduct("title", item.title)?.art)),
        el("span", { class: "order-items__text" }, [el("span", { class: "order-items__name", text: item.title }), el("span", { class: "order-items__meta", text: `${item.variant}, qty ${item.quantity}` })]),
      ]),
    ),
  );
  return el("section", { class: "order-card", "aria-labelledby": titleId }, [
    el("div", { class: "order-card__head" }, [
      el("div", { class: "order-card__id" }, [
        el("h3", { class: "order-card__title", id: titleId, text: `Order ${r.order_number}` }),
        el("p", { class: "order-card__placed", text: `Placed ${shortDate(r.placed)}` }),
      ]),
      el("span", { class: "pill", "data-tone": status.tone, text: status.label }),
    ]),
    orderSteps(r, status),
    items,
    el("div", { class: "order-card__foot" }, [
      el("p", { class: "order-card__total" }, [el("span", { text: "Total" }), el("strong", { text: r.total })]),
      track
        ? el("a", { class: "btn btn--quiet order-card__track", href: track.url, target: "_blank", rel: "noopener noreferrer" }, [svg(ICONS.truck), el("span", { text: "Track package" })])
        : null,
    ]),
    track ? el("p", { class: "order-card__carrier", text: `${track.carrier} tracking ${track.number}` }) : null,
  ]);
}

function productPicks(data) {
  if (!catalog) return [];
  const cited = cleanText(data.response || "").ids.map((id) => findProduct("handle", id)).filter(Boolean);
  if (cited.length) return cited.slice(0, 3);
  if (data.intent !== "product") return [];
  return (data.trace?.retrieved || []).map((id) => findProduct("id", id)).filter(Boolean).slice(0, 3);
}

function buildProductCards(items, onAdd) {
  const list = el("ul", { class: "product-cards", "aria-label": "Products in this answer" });
  for (const p of items) {
    const add = el("button", { class: "btn btn--quiet product-card__add", type: "button", "aria-label": `Add ${p.title} to cart` }, [svg(ICONS.plus), el("span", { text: "Add to cart" })]);
    add.addEventListener("click", () => onAdd(p, add));
    list.append(
      el("li", { class: "product-card" }, [
        el("span", { class: "product-card__art" }, artSvg(p.art)),
        el("span", { class: "product-card__body" }, [
          el("span", { class: "product-card__name", text: p.title }),
          el("span", { class: "product-card__meta" }, [el("span", { class: "product-card__price", text: p.price }), el("span", { class: "product-card__stock", text: p.stock })]),
        ]),
        add,
      ]),
    );
  }
  return list;
}

function markAdded(button, count) {
  button.replaceChildren(svg(ICONS.check), el("span", { text: `Added, ${count} in cart` }));
  button.classList.add("is-added");
  clearTimeout(button._reset);
  button._reset = setTimeout(() => {
    button.replaceChildren(svg(ICONS.plus), el("span", { text: "Add to cart" }));
    button.classList.remove("is-added");
  }, 2400);
}

function lastEmail(messages) {
  for (let i = messages.length - 1; i >= 0; i--) {
    if (messages[i].role !== "user") continue;
    const found = messages[i].content.match(EMAIL_IN_TEXT);
    if (found) return found[found.length - 1];
  }
  return "";
}

function orderReplies(r, email) {
  const n = r.order_number;
  const mail = email ? ` My email is ${email}.` : "";
  const out = [];
  if (canChange(r)) {
    out.push({ label: "Cancel it", text: `Please cancel order ${n}.${mail}` });
    out.push({ label: "Change the address", text: `I need to change the shipping address on order ${n}.${mail}` });
  }
  const items = returnable(r);
  if (items.length === 1) out.push({ label: "Return it", text: `I want to return the ${items[0].title} from order ${n}.${mail}` });
  else if (items.length > 1) out.push({ label: "Return an item", text: `I want to return an item from order ${n}.${mail}` });
  out.push({ label: "Track another order", fill: "Where is my order #" });
  return out;
}

const REPLIES = {
  track: { label: "Track an order", text: "Where is my order #1001? My email is maya.thompson@example.com" },
  gear: { label: "Gear for a cold weekend", text: "I need a tent and a sleeping bag for a cold weekend trip. What do you have?" },
  returns: { label: "What is the return policy?", text: "What is your return policy?" },
  shipping: { label: "How long does shipping take?", text: "How long does standard shipping take, and is it free over $75?" },
};

function replyOptions(data, email) {
  const order = !data.pending && !outcomeKind(data.trace || {}) ? lastLookup(data) : null;
  const picks = order ? orderReplies(order, email) : [];
  const kind = data.trace ? outcomeKind(data.trace) : null;
  let more = ["track", "gear", "returns"];
  if (order) more = ["returns", "shipping"];
  else if (kind) more = ["track", "gear", "returns"];
  else if (data.intent === "product") more = ["returns", "shipping", "track"];
  else if (data.intent === "policy") more = ["gear", "track", "shipping"];
  for (const key of more) {
    if (picks.length >= 3) break;
    if (!picks.some((p) => p.label === REPLIES[key].label)) picks.push(REPLIES[key]);
  }
  return picks.slice(0, 3);
}

function orderFacts(r) {
  const rows = [["Total", r.total], ["Placed", r.placed]];
  if (r.shipping) rows.push(["Shipping", r.shipping]);
  if (r.shipping_address && !r.delivered_on) rows.push(["Ships to", r.shipping_address]);
  if (r.eligibility?.cancel_or_change_address) rows.push(["Cancel or change", r.eligibility.cancel_or_change_address]);
  for (const item of r.eligibility?.returns || []) rows.push([`Return ${item.title}`, item.can_return]);
  return el("dl", { class: "agent-order__facts" }, rows.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })]));
}

function buildOrderState(order) {
  if (!order) return [el("p", { class: "agent__empty", text: "No order yet. Ask about one, like order #1001 or #1023, and its record shows here." })];
  const parts = [];
  const r = order.result;
  const status = r ? orderStatus(r) : null;
  parts.push(
    el("div", { class: "agent-order__head" }, [
      el("p", { class: "agent-order__title", text: `Order ${order.number}` }),
      status ? el("span", { class: "pill pill--night", "data-tone": status.tone, text: status.label }) : null,
    ]),
  );
  if (order.change) parts.push(el("p", { class: `agent-order__change is-${order.change.state}`, text: order.change.text }));
  if (r) {
    parts.push(el("p", { class: "agent-order__items", text: (r.items || []).map((i) => `${i.title}, ${i.variant}, qty ${i.quantity}`).join("; ") }));
    parts.push(orderFacts(r));
  }
  return parts;
}
