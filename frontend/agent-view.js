const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");
const WRITE_TOOLS = { cancel_order: "cancel", update_shipping_address: "address change", request_return: "return" };
const INTENT_NOTES = {
  product: "product question",
  policy: "policy question",
  order: "order request",
  smalltalk: "small talk",
  handoff: "handoff",
  out_of_scope: "out of scope",
};

const STEP_NODES = {
  guard: ["sanitize", "context"],
  route: ["route"],
  lookup: ["retrieve", "order_tools", "handoff"],
  gate: ["gate", "confirm", "execute"],
  verify: ["verify"],
  reply: ["respond"],
};

const STEP_COSTS = { route: ["route"], lookup: ["order_tools"], gate: ["confirm", "reflect"], reply: ["respond"] };

const STEP_HELP = {
  guard: "Blocks obvious tricks before anything else runs.",
  route: "Works out what you're asking for.",
  lookup: "Checks the store's records.",
  gate: "Waits for your yes before changing anything.",
  verify: "Checks that the reply's numbers, dates and order details come from the store's records or policies.",
  reply: "Sends the answer.",
};

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of [].concat(children)) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

function svg(markup, cls = "") {
  const span = document.createElement("span");
  span.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true" class="${cls}">${markup}</svg>`;
  return span.firstChild;
}

function prettyDoc(id) {
  const known = typeof findProduct === "function" ? findProduct("id", id) || findProduct("handle", id) : null;
  return known ? known.title : id.replace(/^policy-/, "").replace(/-/g, " ");
}

function toolChip(tool) {
  const a = tool.args || {};
  if (tool.kind === "policy_check") return { step: "gate", text: `policy check: ${WRITE_TOOLS[tool.name] || tool.name}` };
  if (tool.name === "get_order_status") return { step: "lookup", text: `order status ${a.order_number || ""}`.trim() };
  if (tool.name === "check_inventory") return { step: "lookup", text: `stock: ${a.product_query || ""}`.trim() };
  if (tool.name === "transfer_to_human") return { step: "lookup", text: "handoff recorded" };
  if (WRITE_TOOLS[tool.name]) {
    const ok = typeof tool.result === "object" && tool.result && tool.result.ok;
    return { step: "gate", text: `${WRITE_TOOLS[tool.name]} ${a.order_number || ""} ${ok ? "done" : "refused"}`.trim() };
  }
  return { step: "lookup", text: tool.name.replace(/_/g, " ") };
}

function gateModel(trace, pending) {
  const steps = trace.gate || [];
  const last = (name) => [...steps].reverse().find((g) => g.step === name);
  const policy = last("policy");
  const reason = last("reason_check");
  const confirmation = last("confirmation");
  if (steps.some((g) => g.step === "executed")) return { state: "done", note: "ran after your yes" };
  if (steps.some((g) => g.step === "refused")) return { state: "stop", note: "store refused" };
  if (pending) return { state: "wait", note: "waiting for your yes" };
  if (confirmation && confirmation.label === "decline") return { state: "done", note: "nothing changed" };
  if (policy && !policy.allowed) return { state: "stop", note: "refused by policy" };
  if (reason && !reason.found) return { state: "hold", note: "asked for the reason" };
  return { state: "done", note: "checked" };
}

function stepModel(data) {
  const t = data.trace;
  const ran = new Set(t.path);
  const blocked = t.blocked;
  const steps = [];
  steps.push({ key: "guard", name: "Guard", ...(blocked ? { state: "block", note: "blocked" } : { state: "done", note: "passed" }) });
  steps.push({ key: "route", name: "Route", ...(ran.has("route") ? { state: "done", note: INTENT_NOTES[data.intent] || data.intent } : { state: "skip", note: "" }) });
  let lookup = { name: "Order tools", state: "skip", note: "" };
  if (ran.has("retrieve")) lookup = { name: "Retrieve", state: "done", note: data.intent === "product" ? "catalog" : "policies" };
  else if (ran.has("order_tools")) lookup = { name: "Order tools", state: "done", note: "checked the store's records" };
  else if (ran.has("handoff")) lookup = { name: "Handoff", state: "done", note: "support team" };
  steps.push({ key: "lookup", ...lookup });
  const touchedGate = ran.has("gate") || ran.has("confirm") || ran.has("execute");
  steps.push({ key: "gate", name: "Gate", ...(touchedGate ? gateModel(t, data.pending) : { state: "skip", note: "" }) });
  let verify = { state: "skip", note: "" };
  if (ran.has("verify")) {
    if (t.verify === "not needed") verify = { state: "skip", note: "fixed reply, nothing to check" };
    else if (t.verify === "store-built") verify = { state: "skip", note: "written by code from store records" };
    else if (t.verify.startsWith("fell back")) verify = { state: "stop", note: "safe fallback" };
    else if (t.rewrites) verify = { state: "done", note: "rewrote once", loop: true };
    else verify = { state: "done", note: "facts found in sources" };
  }
  steps.push({ key: "verify", name: "Source check", ...verify });
  steps.push({ key: "reply", name: "Reply", state: "done", note: blocked ? "refused" : "" });
  return steps;
}

function railLabel(steps) {
  const parts = steps.map((s) => {
    if (s.state === "skip") return `${s.name} skipped`;
    return s.note ? `${s.name}: ${s.note}` : s.name;
  });
  return `Agent steps for this reply. ${parts.join(". ")}. Show details.`;
}

function stepTime(nodes, key) {
  const ms = nodes.filter((n) => STEP_NODES[key].includes(n.node)).reduce((sum, n) => sum + n.ms, 0);
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${Math.round(ms)}ms`;
}

function stepCost(costs, key) {
  const usd = (STEP_COSTS[key] || []).reduce((sum, node) => sum + (costs[node] || 0), 0);
  return usd ? `$${usd.toFixed(4)}` : "none";
}

const CONDITION_WORDS = { tags_removed: "missing its tags", opened: "opened", washed: "washed", worn: "worn", used: "used" };
const ADDRESS_WORDS = { address1: "street", address2: "apartment or suite", city: "city", province_code: "state", zip: "ZIP code" };

function plainStep(step) {
  const words = String(step || "step").replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function gateLine(g) {
  const action = WRITE_TOOLS[g.action] || (g.action || "").replace(/_/g, " ");
  switch (g.step) {
    case "forced_change":
      return ["", `The customer asked for the ${action} directly, so it went to the gate`];
    case "condition_check": {
      const words = CONDITION_WORDS[g.condition] || String(g.condition || "").replace(/_/g, " ");
      if (g.stated === "yes") return ["ok", `Item condition from the customer's own words: ${words}`];
      if (g.stated === "no") return ["ok", `The customer said the item is not ${words}`];
      return ["hold", `Not clear from the customer's words whether the item is ${words}`];
    }
    case "address_check": {
      const missing = (g.missing || []).map((m) => ADDRESS_WORDS[m] || String(m).replace(/_/g, " "));
      if (!missing.length) return ["ok", "Every part of the new address came from the customer"];
      const list = missing.length > 1 ? `${missing.slice(0, -1).join(", ")} or ${missing[missing.length - 1]}` : missing[0];
      return ["hold", `The customer did not write the ${list}, so it asked`];
    }
    case "reason_check":
      return g.found ? ["ok", "Reason taken from the customer's own words"] : ["hold", "No reason from the customer, so it asked instead of guessing"];
    case "policy":
      return g.allowed ? ["ok", `Policy check passed for the ${action}`] : ["stop", `Policy refused the ${action}: ${(g.code || "").replace(/_/g, " ")}`];
    case "reflection":
      return [g.verdict === "proceed" ? "ok" : "hold", `Reflection said ${g.verdict}`];
    case "confirmation_requested":
      return ["hold", `Held the ${action} until the customer says yes`];
    case "confirmation":
      return [g.label === "confirm" ? "ok" : "hold", `Customer reply read as ${g.label} (${g.source === "pattern" ? "fixed pattern" : "model"})`];
    case "executed":
      return ["ok", `Ran the ${action} on the demo store`];
    case "refused":
      return ["stop", `The store refused the ${action}`];
    case "self_confirm_nudge":
      return ["hold", "Draft asked for a yes itself, sent back to propose the change through the gate"];
    case "handoff_recorded":
      return ["ok", "Handoff recorded for the support team"];
    default:
      return ["", plainStep(g.step)];
  }
}

const CHECK_LABELS = {
  citations: "Citations point to passages that retrieval returned",
  numbers: "Amounts, dates, times and durations appear in store data or the cited policy",
  identifiers: "Order numbers, tracking numbers and links come from store tools",
  lookup_rule: "No lookup offered by name, phone or email alone",
  retraction: "No store-built message taken back",
};
const CHECK_LIMIT = "These checks confirm where the facts come from. They do not prove that every sentence is right.";

function checkLine(c) {
  const label = CHECK_LABELS[c.check] || c.check.replace(/_/g, " ");
  return c.detail ? `${label}: ${c.ok ? "yes" : "no"}, ${c.detail}` : `${label}: ${c.ok ? "yes" : "no"}`;
}

function argsText(args) {
  return maskEmails(
    Object.entries(args || {})
      .map(([k, v]) => `${k}=${typeof v === "string" ? v : JSON.stringify(v)}`)
      .join(", "),
  );
}

function detailsPanel(data, steps, id) {
  const t = data.trace;
  const rows = steps.map((s) =>
    el("tr", { class: `is-${s.state}` }, [
      el("th", { scope: "row" }, [el("span", { class: "step-name", text: s.name }), el("span", { class: "step-help", text: STEP_HELP[s.key] })]),
      el("td", { text: s.state === "skip" ? s.note || "did not run" : s.note || "done" }),
      el("td", { text: s.state === "skip" ? "" : stepTime(t.nodes, s.key) }),
      el("td", { text: s.state === "skip" ? "" : stepCost(t.node_costs || {}, s.key) }),
    ]),
  );
  const table = el("table", { class: "steps-table" }, [
    el("thead", {}, el("tr", {}, [el("th", { scope: "col", text: "Step" }), el("th", { scope: "col", text: "What happened" }), el("th", { scope: "col", text: "Time" }), el("th", { scope: "col", text: "Model cost" })])),
    el("tbody", {}, rows),
  ]);
  const body = el("div", { class: "inside", id, hidden: "" }, [el("div", { class: "table-wrap" }, table)]);

  if (t.tools.length) {
    const calls = el("div", { class: "inside__row" }, el("p", { class: "inside__key", text: "Tool calls" }));
    for (const c of t.tools) {
      const label = c.kind === "policy_check" ? `policy check: ${c.name}` : `${c.name}(${argsText(c.args)})`;
      calls.append(el("details", { class: "call" }, [el("summary", { text: label }), el("pre", { text: maskEmails(typeof c.result === "string" ? c.result : JSON.stringify(c.result, null, 2)) })]));
    }
    body.append(calls);
  }
  if (t.retrieved && t.retrieved.length) {
    body.append(el("div", { class: "inside__row" }, [el("p", { class: "inside__key", text: "Documents retrieved" }), el("p", { text: t.retrieved.map(prettyDoc).join(", ") })]));
  }
  if (t.checks && t.checks.length) {
    const list = el("ul", { class: "gate-lines" });
    for (const c of t.checks) list.append(el("li", { class: c.ok ? "ok" : "stop", text: checkLine(c) }));
    body.append(el("div", { class: "inside__row" }, [el("p", { class: "inside__key", text: "Source checks" }), list, el("p", { class: "inside__note", text: CHECK_LIMIT })]));
  }
  if (t.gate.length) {
    const list = el("ul", { class: "gate-lines" });
    for (const g of t.gate) {
      const [tone, text] = gateLine(g);
      list.append(el("li", { class: tone, text }));
    }
    body.append(el("div", { class: "inside__row" }, [el("p", { class: "inside__key", text: "Gate decisions" }), list]));
  }
  const tok = t.tokens || {};
  const cached = (tok.cache_read_input_tokens || 0) + (tok.cache_creation_input_tokens || 0);
  body.append(
    el("p", {
      class: "inside__totals",
      text: `${data.latency_s.toFixed(2)}s in all, ${(tok.input_tokens || 0).toLocaleString()} tokens in and ${(tok.output_tokens || 0).toLocaleString()} out${cached ? `, ${cached.toLocaleString()} cached` : ""}, $${(t.cost_usd ?? 0).toFixed(4)} model cost, release ${data.release}`,
    }),
  );
  return body;
}

let railCount = 0;

function addStepTips(button) {
  const nodes = [...button.querySelectorAll(".step")];
  let at = -1;
  const tip = (i) => {
    at = Math.max(0, Math.min(nodes.length - 1, i));
    nodes.forEach((n, k) => n.classList.toggle("is-tipped", k === at));
  };
  button.addEventListener("focus", () => {
    if (button.matches(":focus-visible")) tip(0);
  });
  button.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    tip(at + (e.key === "ArrowRight" ? 1 : -1));
  });
  button.addEventListener("blur", () => {
    at = -1;
    nodes.forEach((n) => n.classList.remove("is-tipped"));
  });
}

function buildBrain(data) {
  const steps = stepModel(data);
  const id = `inside-${++railCount}`;
  const chips = [];
  if (data.trace.blocked) chips.push({ step: "guard", text: "injection pattern" });
  for (const doc of (data.trace.retrieved || []).slice(0, 2)) chips.push({ step: "lookup", text: prettyDoc(doc) });
  for (const tool of data.trace.tools) chips.push(toolChip(tool));

  let order = 0;
  const orderOf = {};
  const track = el("span", { class: "rail__track" });
  steps.forEach((s, i) => {
    if (s.state !== "skip") orderOf[s.key] = order++;
    const node = el("span", { class: `step is-${s.state}${s.loop ? " has-loop" : ""}`, "data-step": s.key, style: `--order:${orderOf[s.key] ?? 0}` }, [
      el("span", { class: "step__dot" }, s.loop ? svg('<path d="M4 12a8 8 0 0 1 14-5.3M20 4v4h-4M20 12a8 8 0 0 1-14 5.3M4 20v-4h4" />', "step__loop") : null),
      el("span", { class: "step__name", text: s.name }),
      el("span", { class: "step__tip", "aria-hidden": "true", text: STEP_HELP[s.key] }),
    ]);
    if (i) track.append(el("span", { class: `rail__link${s.state === "skip" ? "" : " is-on"}`, style: `--order:${orderOf[s.key] ?? 0}` }));
    track.append(node);
  });

  const notes = el("span", { class: "rail__chips" });
  for (const s of steps) {
    if (["wait", "block", "stop", "hold"].includes(s.state) || s.loop) {
      notes.append(el("span", { class: `chip chip--${s.state}${s.loop ? " chip--loop" : ""}`, style: `--order:${orderOf[s.key] ?? 0}`, text: `${s.name}: ${s.note}` }));
    }
  }
  for (const c of chips) notes.append(el("span", { class: "chip", style: `--order:${orderOf[c.step] ?? 0}`, text: c.text }));

  const helpId = `${id}-help`;
  const help = el("span", { class: "sr-only", id: helpId, text: steps.map((s) => `${s.name}: ${STEP_HELP[s.key]}`).join(" ") });
  const button = el("button", { class: "rail", type: "button", "aria-expanded": "false", "aria-controls": id, "aria-label": railLabel(steps), "aria-describedby": helpId }, [
    track,
    notes,
    el("span", { class: "rail__more", "aria-hidden": "true", text: "Details" }),
  ]);
  const panel = detailsPanel(data, steps, id);
  button.addEventListener("click", () => {
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    panel.hidden = !open;
  });
  addStepTips(button);
  const brain = el("div", { class: "brain" }, [button, help, panel]);
  if (!REDUCED_MOTION.matches) {
    brain.classList.add("is-playing");
  }
  return brain;
}

const ANSWERS = {
  confirmed: "you said yes",
  declined: "you said no",
  replaced: "you asked for something else",
  asked: "you asked a question",
  added: "you asked for something more",
  conditional: "you added a condition",
  unclear: "your reply was not a clear yes or no",
};

function settleGate(brain, outcome) {
  const gate = brain && brain.querySelector('.step[data-step="gate"]');
  if (!gate) return;
  gate.classList.remove("is-wait");
  gate.classList.add("is-hold");
  const chip = brain.querySelector(".chip--wait");
  if (chip) {
    chip.className = "chip chip--settled";
    chip.textContent = `Gate: held, then ${ANSWERS[outcome]}`;
  }
  const row = brain.querySelector(".steps-table tr.is-wait td");
  if (row) row.textContent = `held, then ${ANSWERS[outcome]}`;
  const rail = brain.querySelector(".rail");
  rail.setAttribute("aria-label", rail.getAttribute("aria-label").replace("Gate: waiting for your yes", `Gate: held, then ${ANSWERS[outcome]}`));
}

const SHIELD = '<path class="shield__body" d="M12 2.8l7.5 3.1v5.6c0 4.6-3.1 8.2-7.5 9.7-4.4-1.5-7.5-5.1-7.5-9.7V5.9z" /><path class="shield__mark" d="M12 7.6v4.6M12 15.4h.01" /><path class="shield__check" d="M8.4 12.3l2.5 2.5 4.8-5.1" />';

function buildConfirmCard(pending, onAnswer) {
  const yes = el("button", { class: "btn btn--primary", type: "button", text: "Yes, go ahead" });
  const no = el("button", { class: "btn btn--quiet", type: "button", text: "No, keep it" });
  const titleId = `card-${++railCount}`;
  const checks = el("ul", { class: "confirm__checks", "aria-label": "Store policy checks this change passed" });
  (pending.checks || []).forEach((c, i) => checks.append(el("li", { style: `--i:${i}` }, [svg('<path d="M5 12.5l4.2 4.2L19 7" />'), document.createTextNode(c)])));
  const card = el("div", { class: "confirm", role: "group", "aria-labelledby": titleId, "data-state": "open" }, [
    el("div", { class: "confirm__head" }, [
      el("span", { class: "shield" }, svg(SHIELD)),
      el("p", { class: "confirm__title", id: titleId, text: "Confirm this change" }),
      el("span", { class: "sandbox-tag", text: "Demo store" }),
    ]),
    pending.title
      ? el("p", { class: "confirm__summary confirm__lead", "data-summary": pending.summary, text: pending.title })
      : el("p", { class: "confirm__summary", "data-summary": pending.summary, text: `I will ${pending.summary}` }),
    pending.rows && pending.rows.length
      ? el("dl", { class: "confirm__rows" }, pending.rows.flatMap(([label, value]) => [el("dt", { text: label }), el("dd", { text: value })]))
      : null,
    pending.checks && pending.checks.length ? checks : null,
    pending.note ? el("p", { class: "confirm__note", text: pending.note }) : null,
    el("div", { class: "confirm__actions" }, [yes, no]),
    el("p", { class: "confirm__hint", text: "Nothing changes until you say yes." }),
  ]);
  yes.addEventListener("click", () => onAnswer("Yes"));
  no.addEventListener("click", () => onAnswer("No"));
  return card;
}

const ANSWER_TAGS = {
  confirmed: "You said yes",
  declined: "You said no",
  replaced: "You asked for something else",
  asked: "You asked a question",
  added: "You asked for something more",
  conditional: "You added a condition",
  unclear: "Not a clear yes or no",
};

function settleCard(card, outcome) {
  card.dataset.state = outcome;
  card.querySelector(".confirm__title").textContent = "Proposed change";
  card.querySelector(".sandbox-tag").textContent = ANSWER_TAGS[outcome];
}

function outcomeKind(trace) {
  const steps = trace.gate || [];
  if (steps.some((g) => g.step === "executed")) return "done";
  if (steps.some((g) => g.step === "confirmation" && g.label === "decline")) return "kept";
  return null;
}

function buildOutcome(kind, text) {
  const titleId = `outcome-${++railCount}`;
  return el("div", { class: `outcome outcome--${kind}`, role: "group", "aria-labelledby": titleId }, [
    el("div", { class: "outcome__head" }, [
      el("span", { class: "shield" }, svg(SHIELD)),
      el("p", { class: "outcome__title", id: titleId, text: kind === "done" ? "Done" : "Nothing changed" }),
    ]),
    el("p", { class: "outcome__text", text }),
  ]);
}

const EMAIL_RE = /([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;

function maskEmails(text) {
  return text.replace(EMAIL_RE, "$1\u2022\u2022\u2022@$2");
}

const ENDS_TURN = new Set(["wait", "stop", "block"]);

function insideSummary(data) {
  const path = TrailMap.pathFromTrace(data);
  const gate = data.trace ? gateModel(data.trace, data.pending) : { note: "" };
  const notes = {
    guard: "blocked",
    gate: gate.note,
    confirm: "not a clear yes",
    reconfirm: "waiting for your yes",
    verify: path.states.verify === "stop" ? "safe fallback" : "rewrote once",
  };
  const items = [];
  const seen = new Set();
  let ended = false;
  for (const id of path.seq) {
    if (id === "message" || id === "reply" || seen.has(id)) continue;
    const state = path.states[id];
    if (id === "guard" && state !== "block") continue;
    seen.add(id);
    const marked = state && !["on", "ok", "done"].includes(state);
    items.push(marked && notes[id] ? `${TrailMap.NODES[id].label}: ${notes[id]}` : TrailMap.NODES[id].label);
    if (ENDS_TURN.has(state)) {
      ended = true;
      break;
    }
  }
  const ran = path.seq.filter((id) => id !== "message" && id !== "reply").length;
  const took = typeof data.latency_s === "number" ? (data.latency_s < 0.1 ? "under 0.1s" : `${data.latency_s.toFixed(1)}s`) : "";
  return {
    strip: items.slice(-3).join(", "),
    now: ended ? items[items.length - 1] : `${ran} steps${took ? `, ${took}` : ""}`,
  };
}

function resultText(result) {
  if (result === undefined || result === null) return "";
  return maskEmails(typeof result === "string" ? result : JSON.stringify(result, null, 2));
}

function toolCall(c, waiting = false) {
  const label = c.kind === "policy_check" ? `policy check: ${c.name}` : `${c.name}(${argsText(c.args)})`;
  return el("details", { class: `call${waiting ? " is-waiting" : ""}` }, [el("summary", { text: label }), el("pre", { text: waiting ? "Waiting for the result" : resultText(c.result) })]);
}

const CONFIRM_NOTES = {
  confirm: "read as a clear yes",
  decline: "read as a no",
  question: "read as a question",
  addition: "read as a request for something more",
  conditional: "read as a yes with a condition",
  unclear: "not a clear yes or no",
};

const SOURCE_NOTES = {
  passed: ["done", "facts found in sources"],
  rewrite: ["done", "sent back for one rewrite"],
  store_built: ["skip", "written by code from store records"],
  not_needed: ["skip", "fixed reply, nothing to check"],
  trimmed: ["done", "removed a sentence that took back a store message"],
  fallback: ["stop", "safe fallback"],
};

const LINE_NODES = { forced_change: "order_tools", self_confirm_nudge: "order_tools", confirmation: "confirm", executed: "execute", refused: "execute", handoff_recorded: "handoff" };

function gateState(value) {
  const steps = value.steps || [];
  if (value.waiting) return ["wait", "waiting for your yes"];
  if (value.allowed === false) return ["stop", "refused by policy"];
  if (steps.some((s) => s.step === "reason_check" && !s.found && !s.optional)) return ["hold", "asked for the reason"];
  if (steps.some((s) => s.step === "address_check" && (s.missing || []).length)) return ["hold", "asked about the address"];
  return ["done", "checked"];
}

function createTimeline(target, { live = false } = {}) {
  const list = el("ol", { class: `timeline${live ? " is-live" : ""}` });
  target.replaceChildren(list);
  const rows = [];
  const calls = {};
  const counting = live && !REDUCED_MOTION.matches;
  let ticker = 0;

  function paint(row) {
    row.li.className = `tl is-${row.state}${row.running ? " is-running" : ""}`;
    row.note.textContent = row.noteText;
    row.note.hidden = !row.noteText;
  }

  function set(row, state, note) {
    row.state = state;
    if (note !== undefined) row.noteText = note;
    paint(row);
  }

  function tick() {
    const now = performance.now();
    let any = false;
    for (const row of rows) {
      if (!row.running) continue;
      any = true;
      row.time.textContent = `${((now - row.startedAt) / 1000).toFixed(1)}s`;
    }
    if (!any) stopTicking();
  }

  function stopTicking() {
    clearInterval(ticker);
    ticker = 0;
  }

  function lastOf(id) {
    for (let i = rows.length - 1; i >= 0; i--) if (rows[i].id === id) return rows[i];
    return null;
  }

  function grew(row) {
    if (live && api.onRow) api.onRow(row.li);
  }

  function extra(row, cls, node) {
    row.body.querySelector(`:scope > .${cls}`)?.remove();
    if (node) row.body.append(node);
  }

  function lines(row, steps) {
    extra(row, "gate-lines", steps.length ? el("ul", { class: "gate-lines" }, steps.map((g) => {
      const [tone, text] = gateLine(g);
      return el("li", { class: tone, text });
    })) : null);
  }

  const api = {
    start(id) {
      const last = rows[rows.length - 1];
      let row = last && last.id === id ? last : null;
      if (!row) {
        const name = (TrailMap.NODES[id] && TrailMap.NODES[id].label) || plainStep(id);
        const time = el("span", { class: "tl__time" });
        const note = el("p", { class: "tl__note", hidden: "" });
        const body = el("div", { class: "tl__body" }, [el("p", { class: "tl__head" }, [el("span", { class: "tl__name", text: name }), time]), note]);
        const li = el("li", { class: "tl", "data-step": id }, [el("span", { class: "tl__dot", "aria-hidden": "true" }), body]);
        row = { id, li, body, time, note, noteText: "", state: "run", ms: 0, running: false, startedAt: 0, outcome: null };
        rows.push(row);
        list.append(li);
      }
      row.running = true;
      if (row.state === "done") row.state = "run";
      row.startedAt = performance.now() - row.ms;
      if (counting) {
        row.time.textContent = `${(row.ms / 1000).toFixed(1)}s`;
        if (!ticker) ticker = setInterval(tick, 100);
      } else row.time.textContent = "";
      paint(row);
      grew(row);
    },
    done(id, ms) {
      const row = lastOf(id);
      if (!row) return;
      row.ms += ms || 0;
      row.running = false;
      if (row.state === "run") row.state = "done";
      row.time.textContent = TrailMap.formatMs(row.ms);
      paint(row);
    },
    tool(call) {
      const row = lastOf(call.step) || rows[rows.length - 1];
      if (!row) return;
      let box = row.body.querySelector(":scope > .tl__calls");
      if (!box) {
        box = el("div", { class: "tl__calls" });
        row.note.after(box);
      }
      const node = toolCall(call, true);
      calls[call.id] = { node, call };
      box.append(node);
      if (call.name === "get_order_status" && call.args && call.args.order_number) set(row, row.state, `looking up order ${String(call.args.order_number).replace(/^#?/, "#")}`);
      grew(row);
    },
    result(r) {
      const entry = calls[r.id];
      if (!entry) return;
      entry.node.classList.remove("is-waiting");
      entry.node.querySelector("pre").textContent = resultText(r.result);
      const row = lastOf(entry.call.step);
      if (row && r.name === "get_order_status" && r.result && typeof r.result === "object") {
        set(row, row.state, r.result.found ? `found order ${r.result.order_number}` : "no order matched those details");
      }
    },
    gate(value) {
      const row = lastOf("gate");
      if (!row) return;
      const [state, note] = gateState(value);
      set(row, state, note);
      const checks = value.checks || [];
      extra(row, "tl__ticks", checks.length ? el("ul", { class: "tl__ticks", "aria-label": "Store policy checks this change passed" }, checks.map((c, i) => el("li", { style: `--i:${i}` }, [svg('<path d="M5 12.5l4.2 4.2L19 7" />'), document.createTextNode(c)]))) : null);
      lines(row, value.steps || []);
      grew(row);
    },
    source(value) {
      const row = lastOf("verify");
      if (!row) return;
      const [state, note] = SOURCE_NOTES[value.outcome] || ["done", "checked"];
      row.outcome = value.outcome;
      set(row, state, note);
    },
    end(data) {
      stopTicking();
      const t = data.trace || {};
      const gate = gateModel(t, data.pending);
      const gateSteps = t.gate || [];
      const confirmation = [...gateSteps].reverse().find((g) => g.step === "confirmation");
      const executed = gateSteps.some((g) => g.step === "executed");
      for (const row of rows) {
        if (row.running) {
          row.running = false;
          row.time.textContent = TrailMap.formatMs(row.ms);
        }
        switch (row.id) {
          case "guard":
            if (t.blocked) set(row, "block", "blocked");
            else set(row, "done", "passed");
            break;
          case "route":
            set(row, "done", INTENT_NOTES[data.intent] || plainStep(data.intent || "answered").toLowerCase());
            break;
          case "retrieve":
            set(row, "done", data.intent === "product" ? "catalog" : "policies");
            break;
          case "order_tools":
            set(row, "done", row.noteText || "checked the store's records");
            break;
          case "handoff":
            set(row, "done", "support team");
            break;
          case "gate":
            if (row === lastOf("gate")) set(row, gate.state, gate.note);
            break;
          case "confirm":
            set(row, confirmation && !["confirm", "decline"].includes(confirmation.label) ? "hold" : "done", confirmation ? CONFIRM_NOTES[confirmation.label] || plainStep(confirmation.label).toLowerCase() : "read your answer");
            break;
          case "execute":
            set(row, executed ? "done" : "stop", executed ? "ran once" : "the store refused it");
            break;
          case "respond":
            set(row, "done", "wrote the reply");
            break;
          case "reconfirm":
            set(row, data.pending ? "wait" : "done", data.pending ? "waiting for your yes" : "asked again");
            break;
          default:
            paint(row);
        }
      }
      const byRow = new Map();
      for (const g of gateSteps) {
        const row = lastOf(LINE_NODES[g.step] || "gate") || lastOf("gate") || rows[rows.length - 1];
        if (!row) continue;
        if (!byRow.has(row)) byRow.set(row, []);
        byRow.get(row).push(g);
      }
      for (const [row, steps] of byRow) lines(row, steps);
      const retrieve = lastOf("retrieve");
      if (retrieve && t.retrieved && t.retrieved.length) extra(retrieve, "tl__docs", el("p", { class: "tl__docs", text: `Read ${t.retrieved.map(prettyDoc).join(", ")}` }));
      const verify = lastOf("verify");
      if (verify && t.checks && t.checks.length) {
        const passed = t.checks.filter((c) => c.ok).length;
        extra(verify, "tl__checks", el("details", { class: "tl__checks" }, [
          el("summary", { text: `${passed} of ${t.checks.length} source checks passed` }),
          el("ul", { class: "gate-lines" }, t.checks.map((c) => el("li", { class: c.ok ? "ok" : "stop", text: checkLine(c) }))),
        ]));
      }
      const tok = t.tokens || {};
      list.after(el("p", {
        class: "timeline__totals",
        text: `${data.latency_s.toFixed(2)}s in all, ${(tok.input_tokens || 0).toLocaleString()} tokens in, ${(tok.output_tokens || 0).toLocaleString()} out, $${(t.cost_usd ?? 0).toFixed(4)} model cost`,
      }));
    },
    stop() {
      stopTicking();
    },
    onRow: null,
  };
  return api;
}

function timelineHandlers(timeline) {
  return {
    step: (id) => timeline.start(id),
    stepDone: (id, raw, ms) => timeline.done(id, ms),
    tool: (call) => timeline.tool(call),
    toolResult: (r) => timeline.result(r),
    gate: (value) => timeline.gate(value),
    sourceCheck: (value) => timeline.source(value),
  };
}

function buildTimeline(data) {
  const box = el("div");
  const timeline = createTimeline(box);
  const run = Live.createRun(timelineHandlers(timeline));
  for (const { event } of Live.eventsFromReply(data)) run.push(event);
  timeline.end(data);
  return [...box.childNodes];
}
