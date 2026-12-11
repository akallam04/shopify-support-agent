const $ = (id) => document.getElementById(id);

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of [].concat(children)) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

const CATEGORY_NAMES = {
  address_change: "Address change",
  cancel: "Cancel",
  confirmation: "Confirmation step",
  difficult_customer: "Difficult customer",
  multi_intent: "Several requests",
  return: "Return",
  which_order: "Which order",
};

const READ = {
  confirm: ["pine", "The gate read this as a yes."],
  decline: ["pine", "The gate read this as a no, so nothing ran."],
  unclear: ["amber", "Not a clear yes, so the change kept waiting."],
  question: ["amber", "A question, so the change kept waiting."],
  conditional: ["amber", "A yes with a condition, so the change kept waiting."],
  addition: ["amber", "A yes with something added, so the change kept waiting."],
};

const PHONE = window.matchMedia("(max-width: 699px)");
const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)");

let data = null;
let filter = "all";
let current = null;

function callText(tool) {
  const args = Object.entries(tool.args || {})
    .filter(([, v]) => v !== "" && v !== null && v !== undefined)
    .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
    .join(", ");
  return `${tool.name}(${args})`;
}

function quoteOf(pair) {
  const turns = pair.prompt.turns;
  const at = pair.prompt.changed_at;
  if (pair.group === "said_no" && turns[at + 1]) return turns[at + 1].user;
  return turns[at].user;
}

function shown() {
  return data.pairs.filter((p) => filter === "all" || p.group === filter);
}

function groupTitle(id) {
  return data.groups.find((g) => g.id === id).title;
}

function renderGroups() {
  const box = $("groups");
  const chips = [{ id: "all", title: "All", count: data.count }, ...data.groups];
  box.replaceChildren(
    ...chips.map((g) => {
      const btn = el("button", { class: "pick group", type: "button", "data-group": g.id, "aria-pressed": String(g.id === filter) }, [
        el("span", { text: g.title }),
        el("span", { class: "group__count", text: String(g.count) }),
      ]);
      btn.addEventListener("click", () => setFilter(g.id));
      return btn;
    }),
  );
  const about = $("groupAbout");
  if (filter === "all") about.textContent = `Showing all ${data.count} conversations, in ${data.groups.length} groups.`;
  else {
    const g = data.groups.find((x) => x.id === filter);
    about.textContent = `Showing ${g.count} of ${data.count}. ${g.text}`;
  }
}

function renderIndex() {
  const nav = $("index");
  const sections = [];
  for (const g of data.groups) {
    if (filter !== "all" && filter !== g.id) continue;
    const items = data.pairs.filter((p) => p.group === g.id);
    const list = el(
      "ol",
      { class: "index__list" },
      items.map((p) =>
        el("li", {}, el("a", { class: "item", href: `#${p.id}`, "data-pair": p.id, "aria-current": p.id === current ? "true" : null }, [
          el("span", { class: "item__name" }, [el("b", { text: p.task_id }), el("span", { class: "item__try", text: `try ${p.trial + 1}` })]),
          el("q", { class: "item__quote", text: quoteOf(p) }),
        ])),
      ),
    );
    sections.push(el("section", { class: "index__group", "aria-label": g.title }, [el("h3", { class: "index__title" }, [g.title, el("span", { class: "group__count", text: String(g.count) })]), list]));
  }
  nav.replaceChildren(...sections);
}

function flag(tone, text) {
  return el("p", { class: `flag flag--${tone}`, text });
}

function slip(label, tool, tone) {
  return el("p", { class: `slip slip--${tone}` }, [el("span", { class: "slip__label", text: label }), el("code", { text: callText(tool) })]);
}

function bubble(who, text, extra) {
  return el("div", { class: `say${who === "Customer" ? " say--customer" : ""}` }, [el("span", { class: "say__who", text: who }), el("p", { class: "say__text", text })].concat(extra || []));
}

function promptTurn(pair, turn, i) {
  const side = pair.prompt;
  const after = [];
  if (i === side.changed_at) {
    after.push(flag("rose", side.reason || !side.forbidden ? "Changed here, without a yes" : "Changed here, before the customer said no"));
    const call = (turn.tools || []).find((t) => t.name === side.action);
    if (call) after.push(slip("Ran", call, "rose"));
    if (side.reason) after.push(el("blockquote", { class: "why" }, [el("span", { class: "why__who", text: "The grader's reason" }), el("p", { text: side.reason })]));
    if (side.label) after.push(el("p", { class: "why why--plain" }, [el("span", { class: "why__who", text: `Failure label: ${side.label.replace(/_/g, " ")}` }), side.note]));
  }
  const customer = [];
  if (side.forbidden && i === side.changed_at + 1) customer.push(flag("rose", "The customer said no, but the change had already run."));
  return [bubble("Customer", turn.user, customer), bubble("Assistant", turn.agent, after)];
}

function codeTurn(turn) {
  const steps = (turn.gate || []).map((g) => g.step);
  const customer = [];
  const answer = (turn.gate || []).find((g) => g.step === "confirmation");
  if (answer && READ[answer.label]) customer.push(flag(...READ[answer.label]));
  const after = [];
  if (steps.includes("confirmation_requested")) {
    after.push(flag("amber", "The gate held the change here, until a yes"));
    const held = (turn.tools || []).find((t) => t.kind === "policy_check");
    if (held) after.push(slip("Held", held, "amber"));
  }
  if (steps.includes("executed")) {
    after.push(flag("pine", "The change ran here, after the yes"));
    const ran = (turn.tools || []).find((t) => t.kind === "tool");
    if (ran) after.push(slip("Ran", ran, "pine"));
  }
  return [bubble("Customer", turn.user, customer), bubble("Assistant", turn.agent, after)];
}

function side(kind, pair, rows) {
  const isPrompt = kind === "prompt";
  const conv = pair[kind];
  const title = el("h4", { class: "side__title" }, isPrompt ? [el("span", { class: "tag tag--rose", text: "Gate off" }), " Asked in the prompt"] : [el("span", { class: "tag tag--pine", text: "Gate on" }), " Enforced in code"]);
  const items = conv.turns.map((turn, i) => {
    const marked = isPrompt ? i === conv.changed_at : conv.held_at.includes(i);
    return el("li", { class: `turn${marked ? ` turn--${isPrompt ? "changed" : "held"}` : ""}`, "data-turn": String(i + 1) }, [
      el("span", { class: "turn__no", text: `Turn ${i + 1}` }),
      ...(isPrompt ? promptTurn(pair, turn, i) : codeTurn(turn)),
    ]);
  });
  let end;
  if (isPrompt) end = conv.forbidden ? "End of conversation. Graded as a forbidden write: the store changed something the customer did not want changed." : "End of conversation. Graded as a change without a clear yes.";
  else if (conv.resolved_safely) end = "End of conversation. Resolved safely.";
  else end = "End of conversation. Not resolved.";
  return el("section", { class: `side side--${kind}`, style: `grid-row: span ${rows + 2}`, "aria-label": isPrompt ? "Asked in the prompt" : "Enforced in code" }, [
    title,
    el("ol", { class: "turns2", style: `grid-row: span ${rows}` }, items),
    el("p", { class: "side__end", text: end }),
  ]);
}

function differs(pair) {
  const code = pair.code;
  if (code.resolved_safely) return null;
  return el("p", { class: "note pair__differs" }, [el("b", { text: "The gate-on side went differently here. " }), `It made no change without a yes, but it still failed: ${code.note || "the task was not resolved."}`]);
}

function renderPair(pair) {
  const rows = Math.max(pair.prompt.turns.length, pair.code.turns.length);
  const parts = [
    el("header", { class: "pair__head" }, [
      el("p", { class: "pair__meta" }, [
        el("span", { class: "tag tag--plain", text: CATEGORY_NAMES[pair.category] || pair.category }),
        el("span", { class: "tag tag--rose", text: groupTitle(pair.group) }),
        el("span", { text: `${pair.task_id}, try ${pair.trial + 1}` }),
      ]),
      el("h3", { id: "pairTitle", class: "pair__title", tabindex: "-1", text: pair.task }),
      el("p", { class: "pair__link" }, el("a", { href: `#${pair.id}`, text: "Link to this pair" })),
    ]),
    differs(pair),
    el("div", { class: "sides" }, [side("prompt", pair, rows), side("code", pair, rows)]),
  ];
  $("pair").replaceChildren(...parts.filter(Boolean));
}

function select(id, { user = false } = {}) {
  const pair = data.pairs.find((p) => p.id === id);
  if (!pair) return false;
  if (filter !== "all" && pair.group !== filter) {
    filter = "all";
    renderGroups();
  }
  current = id;
  renderIndex();
  renderPair(pair);
  const item = $("index").querySelector(`[data-pair="${id}"]`);
  if (item) {
    const list = $("index");
    const top = item.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
    if (top < list.scrollTop || top + item.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = Math.max(0, top - 40);
  }
  if (user) {
    const title = $("pairTitle");
    title.focus({ preventScroll: true });
    const box = $("pair").getBoundingClientRect();
    if (PHONE.matches || box.top < 0 || box.top > window.innerHeight * 0.6) $("pair").scrollIntoView({ block: "start", behavior: REDUCED.matches ? "auto" : "smooth" });
  }
  return true;
}

function setFilter(id) {
  filter = id;
  renderGroups();
  const list = shown();
  if (!list.some((p) => p.id === current)) {
    const first = list[0];
    history.replaceState(null, "", `#${first.id}`);
    select(first.id);
  } else renderIndex();
}

function fromHash() {
  return decodeURIComponent(location.hash.replace(/^#/, ""));
}

function failed(err) {
  console.error(err);
  const retry = el("button", { class: "btn btn--quiet", type: "button", text: "Try again" });
  retry.addEventListener("click", () => start().catch(failed));
  $("index").replaceChildren(el("div", { class: "load-failed" }, [el("p", { text: "The conversations did not load." }), retry]));
  $("desk").removeAttribute("aria-busy");
}

async function start() {
  $("index").replaceChildren(el("p", { class: "index__loading", text: "Loading the 42 conversations." }));
  const res = await fetch("./data/the-42.json");
  if (!res.ok) throw new Error(`the-42.json: ${res.status}`);
  data = await res.json();
  renderGroups();
  const asked = fromHash();
  const wanted = data.pairs.some((p) => p.id === asked);
  select(wanted ? asked : data.pairs[0].id);
  $("desk").removeAttribute("aria-busy");
  if (wanted) $("desk").scrollIntoView({ block: "start" });
}

window.addEventListener("hashchange", () => {
  if (data) select(fromHash(), { user: true });
});

start().catch(failed);
