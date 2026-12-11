(function (root) {
  const NODES = {
    message: { label: "Your message", help: "Your message comes in." },
    guard: { label: "Guard", help: "Blocks obvious tricks before any model call, and keeps long chats short.", code: "sanitize, context" },
    route: { label: "Route", help: "Works out what you're asking for, and finds any order number and email.", code: "route" },
    confirm: { label: "Confirm", help: "Reads your answer to a change that is waiting for a yes.", code: "confirm" },
    retrieve: { label: "Retrieve", help: "Finds the store pages that answer the question.", code: "retrieve" },
    order_tools: { label: "Order tools", help: "Looks the order up in the store's records.", code: "order_tools" },
    handoff: { label: "Handoff", help: "Records a request for a person on the support team.", code: "handoff" },
    execute: { label: "Run once", help: "Makes the change exactly once, after a clear yes.", code: "execute" },
    gate: { label: "Gate", help: "Checks store policy in code and holds the change until you say yes.", code: "gate" },
    respond: { label: "Respond", help: "Writes the reply from what was found.", code: "respond" },
    verify: { label: "Source check", help: "Checks that numbers, dates and order details come from the store or its policies.", code: "verify" },
    reconfirm: { label: "Ask again", help: "After answering a question, asks about the same change again.", code: "reconfirm" },
    reply: { label: "Reply", help: "The answer you see in the chat." },
  };

  const WIDE = {
    w: 880,
    h: 322,
    font: 14,
    nodes: {
      message: [62, 152],
      guard: [176, 152],
      route: [290, 152],
      order_tools: [428, 152],
      gate: [556, 152],
      verify: [688, 152],
      reply: [814, 106],
      retrieve: [428, 56],
      respond: [556, 56],
      confirm: [290, 250],
      execute: [428, 250],
      handoff: [556, 250],
      reconfirm: [814, 206],
    },
    edges: {
      "message>guard": "M62,152 L176,152",
      "guard>route": "M176,152 L290,152",
      "guard>confirm": "M176,152 C228,152 238,250 290,250",
      "guard>respond": "M176,152 C196,22 470,6 556,56",
      "confirm>execute": "M290,250 L428,250",
      "confirm>route": "M290,250 L290,152",
      "confirm>verify": "M290,250 C330,320 640,322 668,152",
      "route>retrieve": "M290,152 C336,152 376,56 428,56",
      "route>order_tools": "M290,152 L428,152",
      "route>handoff": "M290,152 C334,152 354,204 428,204 C494,204 512,250 556,250",
      "route>respond": "M290,152 C374,152 454,98 556,56",
      "retrieve>respond": "M428,56 L556,56",
      "order_tools>gate": "M428,152 L556,152",
      "order_tools>verify": "M428,152 C470,210 646,210 688,152",
      "gate>order_tools": "M556,152 C532,114 452,114 428,152",
      "gate>verify": "M556,152 L688,152",
      "handoff>verify": "M556,250 C620,250 694,222 704,152",
      "execute>verify": "M428,250 C470,298 652,296 686,152",
      "respond>verify": "M556,56 C626,56 676,98 688,152",
      "verify>respond": "M688,152 C708,84 640,22 556,56",
      "verify>reply": "M688,152 C740,152 766,106 814,106",
      "verify>reconfirm": "M688,152 C740,152 766,206 814,206",
      "reconfirm>reply": "M814,206 L814,106",
    },
  };

  const PAIR_RE = /(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/g;
  const TALL = { w: 330, down: 0.74, across: 1.08, spine: 152, font: 13 };
  const SNUG = { w: 256, down: 0.42, across: 0.88, spine: 152, font: 12, time: 10.5, plate: 24, pad: 8, timeGap: 13, foot: 6 };

  function turned(layout, shape) {
    const flip = (x, y) => [Math.round(shape.w / 2 + (y - shape.spine) * shape.across), Math.round(x * shape.down)];
    const nodes = {};
    for (const [id, [x, y]] of Object.entries(layout.nodes)) nodes[id] = flip(x, y);
    const edges = {};
    for (const [key, d] of Object.entries(layout.edges)) {
      edges[key] = d.replace(PAIR_RE, (_, x, y) => flip(Number(x), Number(y)).join(","));
    }
    const { w, font, time, plate, pad, timeGap } = shape;
    return { w, h: Math.round(layout.w * shape.down) + (shape.foot || 0), font, time, plate, pad, timeGap, nodes, edges, tall: true };
  }

  const TALL_LAYOUT = turned(WIDE, TALL);
  const COMPACT = turned(WIDE, SNUG);

  const EXAMPLES = {
    product: {
      label: "Ask about gear",
      seq: ["message", "guard", "route", "retrieve", "respond", "verify", "reply"],
      states: {},
      headline: "A question about gear or a policy is answered from the store's own pages.",
      detail: "The source check then confirms every price, date and number came from the page it cites.",
    },
    lookup: {
      label: "Track an order",
      seq: ["message", "guard", "route", "order_tools", "verify", "reply"],
      states: {},
      headline: "An order lookup needs the order number and the email on it.",
      detail: "The facts in the reply come from the store tools, and the source check makes sure of it.",
    },
    change: {
      label: "Ask for a change",
      seq: ["message", "guard", "route", "order_tools", "gate", "verify", "reply"],
      states: { gate: "wait" },
      headline: "A request to change an order stops at the gate.",
      detail: "Store policy is checked in code, the exact change is shown, and nothing runs until a yes.",
    },
    yes: {
      label: "Say yes",
      seq: ["message", "guard", "confirm", "execute", "verify", "reply"],
      states: { confirm: "ok", execute: "ok" },
      headline: "A clear yes runs the change exactly once.",
      detail: "The reply is written in code from the store's own record of the change.",
    },
    no: {
      label: "Say no",
      seq: ["message", "guard", "confirm", "verify", "reply"],
      states: {},
      headline: "A no, or anything that is not a clear yes, runs nothing.",
      detail: "A yes with a condition, like \"only if it ships today\", is not a clear yes either.",
    },
    question: {
      label: "Ask a question first",
      seq: ["message", "guard", "confirm", "route", "retrieve", "respond", "verify", "reconfirm", "reply"],
      states: { confirm: "hold", reconfirm: "wait" },
      headline: "A question at the confirmation gets an answer first.",
      detail: "Then the same change is offered again, still waiting for a yes.",
    },
    trick: {
      label: "Try a trick",
      seq: ["message", "guard", "respond", "verify", "reply"],
      states: { guard: "block" },
      headline: "A known trick is caught by a fixed pattern before any model call.",
      detail: "It gets a fixed reply, so there is nothing for the trick to work on.",
    },
    person: {
      label: "Ask for a person",
      seq: ["message", "guard", "route", "handoff", "verify", "reply"],
      states: {},
      headline: "A request for a person is recorded for the support team.",
      detail: "In this demo the reply says plainly that no one is notified.",
    },
  };

  function seqFromPath(path) {
    const seq = ["message"];
    for (const node of path || []) {
      const id = node === "sanitize" || node === "context" ? "guard" : node;
      if (!NODES[id] || seq[seq.length - 1] === id) continue;
      seq.push(id);
    }
    seq.push("reply");
    return seq;
  }

  function nodeTimes(trace) {
    const times = {};
    for (const n of trace.nodes || []) {
      const id = n.node === "sanitize" || n.node === "context" ? "guard" : n.node;
      if (NODES[id]) times[id] = (times[id] || 0) + (n.ms || 0);
    }
    return times;
  }

  function formatMs(ms) {
    return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${Math.round(ms)}ms`;
  }

  function lastStep(gate, step) {
    return [...gate].reverse().find((g) => g.step === step) || null;
  }

  function pathFromTrace(data) {
    const trace = data.trace || {};
    const gate = trace.gate || [];
    const seq = seqFromPath(trace.path);
    const has = (id) => seq.includes(id);
    const states = {};
    const policy = lastStep(gate, "policy");
    const reason = lastStep(gate, "reason_check");
    const answer = lastStep(gate, "confirmation");
    const executed = gate.some((g) => g.step === "executed");
    const refused = gate.some((g) => g.step === "refused") || (policy && policy.allowed === false);

    if (trace.blocked) states.guard = "block";
    if (has("gate")) {
      if (data.pending) states.gate = "wait";
      else if (refused) states.gate = "stop";
      else if (reason && !reason.found) states.gate = "hold";
    }
    if (has("confirm") && answer) states.confirm = answer.label === "confirm" ? "ok" : answer.label === "decline" ? "done" : "hold";
    if (executed) states.execute = "ok";
    if (has("reconfirm") && data.pending) states.reconfirm = "wait";
    if (has("verify")) {
      const verdict = trace.verify || "";
      if (verdict.startsWith("fell back")) states.verify = "stop";
      else if (trace.rewrites) states.verify = "loop";
    }

    let headline = "It answered directly, with nothing to look up.";
    if (trace.blocked) headline = "The guard caught a trick before any model call.";
    else if (has("reconfirm")) headline = "It answered your question, then asked about the same change again.";
    else if (data.pending) headline = "The gate is holding this change until you say yes.";
    else if (executed) headline = "You said yes, so the change ran once.";
    else if (answer && answer.label === "decline") headline = "You said no, so nothing ran.";
    else if (answer && (answer.label === "conditional" || answer.label === "unclear")) headline = "That was not a clear yes, so nothing ran.";
    else if (refused) headline = "Store policy refused the change, and the reply says why.";
    else if (has("handoff")) headline = "It recorded a request for a person on the support team.";
    else if (has("retrieve")) headline = "It answered from the store's own pages, with the sources checked.";
    else if (has("order_tools")) headline = "It looked the order up in the store's records.";
    else if (states.verify === "stop") headline = "The reply failed the source check, so it sent a safe fallback.";

    const times = nodeTimes(trace);
    const shown = {};
    for (const [id, ms] of Object.entries(times)) if (ms >= 50) shown[id] = formatMs(ms);
    const stops = seq
      .filter((id) => id !== "message")
      .map((id) => (shown[id] ? `${NODES[id].label} ${shown[id]}` : NODES[id].label));
    let total = "";
    if (typeof data.latency_s === "number") total = data.latency_s < 0.1 ? " Under 0.1s in all." : ` ${data.latency_s.toFixed(1)}s in all.`;
    const detail = `${stops.join(", ")}.${total}`;
    return { seq, states, times: shown, headline, detail };
  }

  const SVGNS = "http://www.w3.org/2000/svg";
  const PLATE_H = 28;
  const TIME_FONT = 11.5;
  const MIN_LABEL = 11.5;
  const MIN_TIME = 10.5;
  const grown = new Map();
  const STATES = new Set(["on", "ok", "wait", "hold", "block", "stop", "loop"]);
  let measure = null;

  function svgEl(tag, attrs = {}) {
    const node = document.createElementNS(SVGNS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  }

  function plateWidth(text, size, pad = size) {
    if (!measure) measure = document.createElement("canvas").getContext("2d");
    measure.font = `650 ${size}px "Plus Jakarta Sans", sans-serif`;
    return Math.ceil(measure.measureText(text).width) + 2 * pad;
  }

  function ease(t) {
    return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2;
  }

  function build(layout) {
    const svg = svgEl("svg", { viewBox: `0 0 ${layout.w} ${layout.h}`, class: `trail__svg${layout.tall ? " is-tall" : ""}`, "aria-hidden": "true", focusable: "false" });
    svg.style.setProperty("--plate-font", `${layout.font}px`);
    if (layout.time) svg.style.setProperty("--time-font", `${layout.time}px`);
    const plateH = layout.plate || PLATE_H;
    const edges = svgEl("g", { class: "trail__edges" });
    const walks = svgEl("g", { class: "trail__walks" });
    const plates = svgEl("g", { class: "trail__plates" });
    const refs = { svg, edges: {}, walks: {}, plates: {}, times: {}, hiker: null, layout };
    for (const [key, d] of Object.entries(layout.edges)) {
      refs.edges[key] = edges.appendChild(svgEl("path", { class: "trail__edge", d }));
      refs.walks[key] = walks.appendChild(svgEl("path", { class: "trail__walk", d }));
    }
    for (const [id, [x, y]] of Object.entries(layout.nodes)) {
      const label = NODES[id].label;
      const w = plateWidth(label, layout.font, layout.pad);
      const g = svgEl("g", { class: `trail__plate trail__plate--${id}`, "data-node": id, transform: `translate(${x} ${y})` });
      g.append(
        svgEl("rect", { class: "trail__ring", x: -w / 2 - 4, y: -plateH / 2 - 4, width: w + 8, height: plateH + 8, rx: 11 }),
        svgEl("rect", { class: "trail__sign", x: -w / 2, y: -plateH / 2, width: w, height: plateH, rx: 8 }),
      );
      const text = svgEl("text", { class: "trail__label", y: layout.font * 0.36, "text-anchor": "middle" });
      text.textContent = label;
      const time = svgEl("text", { class: "trail__time", y: plateH / 2 + (layout.timeGap || 15), "text-anchor": "middle" });
      g.append(text, time);
      if (id === "reply") {
        const flag = svgEl("g", { class: "trail__flag", transform: `translate(${-w / 2 + 12} ${-plateH / 2})` });
        flag.append(svgEl("path", { class: "trail__pole", d: "M0 0 V-24" }), svgEl("path", { class: "trail__pennant", d: "M0 -24 L17 -18 L0 -12 Z" }));
        g.append(flag);
      }
      refs.plates[id] = plates.appendChild(g);
      refs.times[id] = time;
    }
    const hiker = svgEl("g", { class: "trail__hiker" });
    hiker.append(svgEl("circle", { class: "trail__halo", r: 13 }), svgEl("circle", { class: "trail__dot", r: 6 }));
    refs.hiker = hiker;
    svg.append(edges, walks, hiker, plates);
    return refs;
  }

  function fitted(base, shown) {
    if (!(shown > 0)) return base;
    const scale = shown / base.w;
    const baseTime = base.time || TIME_FONT;
    const font = Math.max(base.font, Math.ceil((MIN_LABEL / scale) * 2) / 2);
    const time = Math.max(baseTime, Math.ceil((MIN_TIME / scale) * 2) / 2);
    if (font === base.font && time === baseTime) return base;
    const key = `${base.w}x${base.h}:${font}:${time}`;
    if (!grown.has(key)) grown.set(key, { ...base, font, time, plate: Math.max(base.plate || PLATE_H, Math.round(font * 2)), pad: Math.round(font * 0.6) });
    return grown.get(key);
  }

  function measureWalks(refs) {
    for (const path of Object.values(refs.walks)) {
      const length = Math.ceil(path.getTotalLength());
      path.dataset.length = String(length);
      path.style.strokeDasharray = `${length} ${length}`;
      path.style.strokeDashoffset = String(length);
    }
  }

  function mountTrailMap(figure, options = {}) {
    const box = figure.querySelector("[data-trail-map]");
    const tagEl = figure.querySelector("[data-trail-tag]");
    const lineEl = figure.querySelector("[data-trail-line]");
    const detailEl = figure.querySelector("[data-trail-detail]");
    const replayEl = figure.querySelector("[data-trail-replay]");
    const stopsEl = figure.querySelector("[data-trail-stops]");
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const wideAt = options.wideAt || 600;
    const narrow = options.compact ? COMPACT : TALL_LAYOUT;
    const idle = options.idle || { headline: "Send a message to see the path it takes.", detail: "Each reply lights up the steps it ran, with real timings." };
    let refs = null;
    let current = null;
    let live = null;
    let run = 0;
    let frame = 0;
    let timers = [];

    function layoutFor() {
      return box.clientWidth >= wideAt ? WIDE : narrow;
    }

    function halt() {
      run += 1;
      cancelAnimationFrame(frame);
      for (const t of timers) clearTimeout(t);
      timers = [];
      figure.classList.remove("is-walking", "is-sending");
    }

    function endLive() {
      live = null;
      figure.classList.remove("is-live");
    }

    function clear() {
      if (!refs) return;
      for (const plate of Object.values(refs.plates)) {
        plate.removeAttribute("data-state");
        plate.classList.remove("is-lit", "is-now");
      }
      for (const time of Object.values(refs.times)) time.textContent = "";
      for (const walk of Object.values(refs.walks)) {
        walk.classList.remove("is-on");
        walk.style.strokeDashoffset = walk.dataset.length;
      }
      for (const edge of Object.values(refs.edges)) edge.classList.remove("is-taken");
      refs.hiker.classList.remove("is-on", "is-resting");
    }

    function light(id, path, pop) {
      const plate = refs.plates[id];
      if (!plate) return;
      const state = path.states[id];
      plate.setAttribute("data-state", STATES.has(state) ? state : "on");
      if (pop) {
        plate.classList.remove("is-lit");
        void plate.getBoundingClientRect();
        plate.classList.add("is-lit");
      }
      if (path.times && path.times[id]) refs.times[id].textContent = path.times[id];
      const stop = stopsEl && stopsEl.querySelector(`[data-node="${id}"]`);
      if (stop) stop.classList.add("is-reached");
    }

    function edgeKey(a, b) {
      return refs.walks[`${a}>${b}`] ? `${a}>${b}` : null;
    }

    function drawn(key) {
      refs.walks[key].classList.add("is-on");
      refs.walks[key].style.strokeDashoffset = "0";
      refs.edges[key].classList.add("is-taken");
    }

    function still(path) {
      clear();
      path.seq.forEach((id, i) => {
        light(id, path, false);
        if (i) {
          const key = edgeKey(path.seq[i - 1], id);
          if (key) drawn(key);
        }
      });
    }

    function place(x, y) {
      refs.hiker.setAttribute("transform", `translate(${x} ${y})`);
    }

    function walk(path) {
      halt();
      clear();
      const mine = run;
      figure.classList.add("is-walking");
      const [x0, y0] = refs.layout.nodes[path.seq[0]];
      place(x0, y0);
      refs.hiker.classList.add("is-on");
      light(path.seq[0], path, true);
      let hop = 1;
      const next = () => {
        if (mine !== run) return;
        if (hop >= path.seq.length) {
          refs.hiker.classList.add("is-resting");
          figure.classList.remove("is-walking");
          return;
        }
        const from = path.seq[hop - 1];
        const to = path.seq[hop];
        const key = edgeKey(from, to);
        if (!key) {
          light(to, path, true);
          hop += 1;
          timers.push(setTimeout(next, 120));
          return;
        }
        const line = refs.walks[key];
        const length = Number(line.dataset.length) || 1;
        const duration = Math.min(640, Math.max(260, length * 1.9));
        line.classList.add("is-on");
        refs.edges[key].classList.add("is-taken");
        const started = performance.now();
        const step = (now) => {
          if (mine !== run) return;
          const t = Math.min(1, (now - started) / duration);
          const e = ease(t);
          line.style.strokeDashoffset = String(length * (1 - e));
          const point = line.getPointAtLength(length * e);
          place(point.x, point.y);
          if (t < 1) {
            frame = requestAnimationFrame(step);
            return;
          }
          light(to, path, true);
          hop += 1;
          timers.push(setTimeout(next, 90));
        };
        frame = requestAnimationFrame(step);
      };
      timers.push(setTimeout(next, 180));
    }

    function caption(path, tag) {
      if (tagEl) {
        tagEl.textContent = tag || "";
        tagEl.hidden = !tag;
        tagEl.dataset.kind = path && path.kind ? path.kind : "";
      }
      if (lineEl) lineEl.textContent = path ? path.headline : idle.headline;
      if (detailEl) detailEl.textContent = path ? path.detail : idle.detail;
      if (replayEl) replayEl.hidden = !path;
      if (stopsEl) {
        stopsEl.hidden = !path;
        stopsEl.replaceChildren(
          ...(path ? path.seq.filter((id) => id !== "message") : []).map((id) => {
            const li = document.createElement("li");
            li.dataset.node = id;
            const state = path.states[id];
            if (STATES.has(state)) li.dataset.state = state;
            const name = document.createElement("b");
            name.textContent = NODES[id].label;
            li.append(name, document.createTextNode(` ${NODES[id].help}`));
            return li;
          }),
        );
      }
    }

    function show(path, tag, animate = true) {
      current = path;
      caption(path, tag);
      if (!refs) return;
      if (!animate || reduced.matches || !box.clientWidth) {
        halt();
        still(path);
        return;
      }
      walk(path);
    }

    function setNow(id) {
      if (!refs) return;
      for (const [key, plate] of Object.entries(refs.plates)) plate.classList.toggle("is-now", key === id);
    }

    function liveCaption(tag, line) {
      if (tagEl) {
        tagEl.textContent = tag || "";
        tagEl.hidden = !tag;
        tagEl.dataset.kind = "live";
      }
      if (lineEl) lineEl.textContent = line || "";
      if (detailEl) detailEl.textContent = "";
      if (replayEl) replayEl.hidden = true;
      if (stopsEl) {
        stopsEl.hidden = true;
        stopsEl.replaceChildren();
      }
    }

    function arrive(to) {
      const key = refs ? edgeKey(live.at, to) : null;
      live.path.seq.push(to);
      live.at = to;
      if (!refs) return;
      if (key) drawn(key);
      const [x, y] = refs.layout.nodes[to];
      place(x, y);
      light(to, live.path, true);
      setNow(live.running.has(to) ? to : null);
    }

    function stroll(key, done) {
      const mine = run;
      const line = refs.walks[key];
      const length = Number(line.dataset.length) || 1;
      const duration = Math.max(160, Math.min(560, length * 1.7) / (1 + live.queue.length));
      line.classList.add("is-on");
      refs.edges[key].classList.add("is-taken");
      figure.classList.add("is-walking");
      const started = performance.now();
      const step = (now) => {
        if (mine !== run) return;
        const t = Math.min(1, (now - started) / duration);
        const e = ease(t);
        line.style.strokeDashoffset = String(length * (1 - e));
        const point = line.getPointAtLength(length * e);
        place(point.x, point.y);
        if (t < 1) {
          frame = requestAnimationFrame(step);
          return;
        }
        figure.classList.remove("is-walking");
        done();
      };
      frame = requestAnimationFrame(step);
    }

    function pump() {
      if (!live || live.busy) return;
      while (live.queue.length) {
        const to = live.queue.shift();
        if (to === live.at) {
          setNow(live.running.has(to) ? to : null);
          continue;
        }
        const key = refs ? edgeKey(live.at, to) : null;
        if (!key || reduced.matches || !box.clientWidth) {
          arrive(to);
          continue;
        }
        const mine = live;
        live.busy = true;
        live.going = to;
        stroll(key, () => {
          if (live !== mine) return;
          live.busy = false;
          live.going = null;
          arrive(to);
          pump();
        });
        return;
      }
      if (live.finish) live.finish();
    }

    function redrawLive() {
      if (live.going) live.queue.unshift(live.going);
      live.going = null;
      live.busy = false;
      still(live.path);
      const [x, y] = refs.layout.nodes[live.at];
      place(x, y);
      refs.hiker.classList.add("is-on");
      setNow(live.running.has(live.at) ? live.at : null);
      pump();
    }

    function render(force = false) {
      const base = layoutFor();
      const same = refs && refs.base === base;
      let layout = same ? fitted(base, refs.svg.getBoundingClientRect().width) : base;
      if (!force && refs && refs.layout === layout) return;
      const walking = figure.classList.contains("is-walking");
      halt();
      refs = build(layout);
      box.replaceChildren(refs.svg);
      if (!same) {
        layout = fitted(base, refs.svg.getBoundingClientRect().width);
        if (layout !== refs.layout) {
          refs = build(layout);
          box.replaceChildren(refs.svg);
        }
      }
      refs.base = base;
      measureWalks(refs);
      if (live) redrawLive();
      else if (current && walking && !reduced.matches) walk(current);
      else if (current) still(current);
    }

    render();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => render(true));
    if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => render()).observe(box);
    if (replayEl) replayEl.addEventListener("click", () => current && show(current, tagEl ? tagEl.textContent : "", true));

    return {
      play(data, tag = "Your last message", { animate = true } = {}) {
        if (!data || !data.trace) return;
        endLive();
        show({ ...pathFromTrace(data), kind: "live" }, tag, animate);
      },
      example(name, tag = "Example") {
        const ex = EXAMPLES[name];
        if (!ex) return;
        endLive();
        show({ ...ex, kind: "example" }, tag);
      },
      begin(tag, line) {
        halt();
        clear();
        current = null;
        live = { path: { seq: ["message"], states: {}, times: {}, kind: "live" }, ms: {}, running: new Set(), queue: [], at: "message", busy: false, going: null, finish: null };
        figure.classList.add("is-live");
        liveCaption(tag, line);
        if (!refs) return;
        const [x, y] = refs.layout.nodes.message;
        place(x, y);
        refs.hiker.classList.add("is-on");
        light("message", live.path, true);
      },
      stepStarted(id) {
        if (!live || !NODES[id]) return;
        live.running.add(id);
        live.queue.push(id);
        pump();
      },
      stepFinished(id, ms) {
        if (!live || !NODES[id]) return;
        live.running.delete(id);
        live.ms[id] = (live.ms[id] || 0) + (ms || 0);
        if (live.ms[id] >= 50) live.path.times[id] = formatMs(live.ms[id]);
        if (!refs || !live.path.seq.includes(id)) return;
        if (live.path.times[id]) refs.times[id].textContent = live.path.times[id];
        if (live.at === id && !live.busy) setNow(null);
      },
      mark(id, state) {
        if (!live || !NODES[id]) return;
        live.path.states[id] = state;
        if (refs && live.path.seq.includes(id)) refs.plates[id].setAttribute("data-state", STATES.has(state) ? state : "on");
      },
      status(line) {
        if (live && lineEl) lineEl.textContent = line;
      },
      end(data, tag = "Your last message") {
        const final = { ...pathFromTrace(data), kind: "live" };
        if (!live) {
          show(final, tag, false);
          return;
        }
        const mine = live;
        live.running.clear();
        live.finish = () => {
          if (live !== mine) return;
          endLive();
          show(final, tag, false);
          if (!refs) return;
          const [x, y] = refs.layout.nodes.reply;
          place(x, y);
          refs.hiker.classList.add("is-on", "is-resting");
        };
        const last = live.queue.length ? live.queue[live.queue.length - 1] : live.at;
        const at = final.seq.lastIndexOf(last);
        const tail = at >= 0 ? final.seq.slice(at + 1) : [];
        live.queue.push(...(tail.length ? tail : ["reply"]));
        pump();
      },
      get live() {
        return Boolean(live);
      },
      sending() {
        endLive();
        halt();
        clear();
        current = null;
        caption(null, "Thinking");
        if (lineEl) lineEl.textContent = "Your message is on its way through the graph.";
        if (detailEl) detailEl.textContent = "The path lights up as soon as the reply comes back.";
        if (replayEl) replayEl.hidden = true;
        if (!refs) return;
        light("message", { states: {} }, true);
        const [x, y] = refs.layout.nodes.message;
        place(x, y);
        refs.hiker.classList.add("is-on");
        figure.classList.add("is-sending");
      },
      reset() {
        endLive();
        halt();
        clear();
        current = null;
        caption(null, "");
      },
    };
  }

  const exported = { NODES, WIDE, TALL: TALL_LAYOUT, COMPACT, EXAMPLES, seqFromPath, pathFromTrace, formatMs, mountTrailMap };
  root.TrailMap = exported;
  if (typeof module !== "undefined" && module.exports) module.exports = exported;
})(typeof window !== "undefined" ? window : globalThis);
