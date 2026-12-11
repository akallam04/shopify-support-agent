(function (root) {
  const GUARD_NODES = new Set(["sanitize", "context"]);
  const WRITE_TOOLS = new Set(["cancel_order", "update_shipping_address", "request_return"]);
  const GATE_NODE_STEPS = new Set(["condition_check", "address_check", "reason_check", "policy", "reflection", "confirmation_requested"]);

  const STATUS = {
    guard: "Reading your message",
    route: "Working out what you need",
    confirm: "Reading your answer",
    retrieve: "Finding the store pages that answer this",
    order_tools: "Looking up the order",
    handoff: "Recording a request for the support team",
    gate: "Checking the change against store policy",
    execute: "Making the change",
    respond: "Writing the reply",
    verify: "Checking the reply against store records",
    reconfirm: "Asking about the same change again",
  };

  function stepId(node) {
    return GUARD_NODES.has(node) ? "guard" : node;
  }

  function orderNumber(args) {
    const n = args && args.order_number;
    return n ? `#${String(n).replace(/^#/, "")}` : "";
  }

  function statusFor(step, call) {
    if (call && call.name === "get_order_status" && orderNumber(call.args)) return `Looking up order ${orderNumber(call.args)}`;
    return STATUS[step] || "Working on it";
  }

  function parseJson(text, fallback) {
    try {
      return JSON.parse(text);
    } catch {
      return fallback;
    }
  }

  function sseParser(onData) {
    let buffer = "";
    let lines = [];
    function take(line) {
      if (line === "") {
        if (lines.length) onData(lines.join("\n"));
        lines = [];
        return;
      }
      if (line[0] === ":") return;
      const at = line.indexOf(":");
      if ((at < 0 ? line : line.slice(0, at)) !== "data") return;
      const value = at < 0 ? "" : line.slice(at + 1);
      lines.push(value[0] === " " ? value.slice(1) : value);
    }
    return {
      push(chunk) {
        buffer += chunk;
        const parts = buffer.split("\n");
        buffer = parts.pop();
        for (const part of parts) take(part.endsWith("\r") ? part.slice(0, -1) : part);
      },
    };
  }

  async function readEvents(body, onEvent) {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let open = true;
    const parser = sseParser((text) => {
      if (open && onEvent(JSON.parse(text)) === false) open = false;
    });
    try {
      while (open) {
        const { value, done } = await reader.read();
        if (done) {
          parser.push(decoder.decode());
          return;
        }
        parser.push(decoder.decode(value, { stream: true }));
      }
    } finally {
      reader.cancel().catch(() => {});
    }
  }

  function createRun(on) {
    const calls = {};
    let state = "new";
    let text = null;
    let step = null;
    const call = (name, ...args) => {
      if (on[name]) on[name](...args);
    };
    return {
      get state() {
        return state;
      },
      push(e) {
        if (state === "done" || !e || typeof e.type !== "string") return;
        if (state === "new") {
          if (e.type === "RUN_ERROR") {
            state = "done";
            call("error", e);
            return;
          }
          if (e.type !== "RUN_STARTED") throw new Error(`the stream began with ${e.type}`);
          state = "running";
          call("start", e);
          return;
        }
        switch (e.type) {
          case "STEP_STARTED":
            step = stepId(e.stepName);
            call("step", step, e.stepName);
            break;
          case "STEP_FINISHED":
            call("stepDone", stepId(e.stepName), e.stepName, Number(e.metadata && e.metadata.ms) || 0);
            break;
          case "TOOL_CALL_START":
            calls[e.toolCallId] = { id: e.toolCallId, name: e.toolCallName, kind: (e.metadata && e.metadata.kind) || "tool", step, args: "" };
            break;
          case "TOOL_CALL_ARGS":
            if (calls[e.toolCallId]) calls[e.toolCallId].args += e.delta || "";
            break;
          case "TOOL_CALL_END": {
            const c = calls[e.toolCallId];
            if (c) call("tool", { ...c, args: parseJson(c.args || "{}", {}) });
            break;
          }
          case "TOOL_CALL_RESULT": {
            const c = calls[e.toolCallId];
            call("toolResult", { id: e.toolCallId, name: c ? c.name : "", step: c ? c.step : step, result: parseJson(e.content, e.content) });
            break;
          }
          case "CUSTOM":
            if (e.name === "gate") call("gate", e.value || {});
            else if (e.name === "source_check") call("sourceCheck", e.value || {});
            break;
          case "TEXT_MESSAGE_START":
            text = "";
            break;
          case "TEXT_MESSAGE_CONTENT":
            if (text !== null) text += e.delta || "";
            break;
          case "TEXT_MESSAGE_END":
            if (text !== null) call("text", text);
            text = null;
            break;
          case "RUN_FINISHED":
            state = "done";
            call("finish", e.result);
            break;
          case "RUN_ERROR":
            state = "done";
            call("error", e);
            break;
          default:
            break;
        }
      },
    };
  }

  function toolNode(tool, path) {
    if (tool.kind === "policy_check") return "gate";
    if (tool.name === "transfer_to_human") return "handoff";
    if (WRITE_TOOLS.has(tool.name)) return path.includes("execute") ? "execute" : "gate";
    return "order_tools";
  }

  function gateValue(data) {
    const steps = (data.trace.gate || []).filter((g) => GATE_NODE_STEPS.has(g.step));
    const policy = [...steps].reverse().find((g) => g.step === "policy");
    return {
      action: (data.pending && data.pending.action) || (policy && policy.action) || (steps[0] && steps[0].action) || "",
      waiting: Boolean(data.pending),
      allowed: policy ? Boolean(policy.allowed) : null,
      checks: (data.pending && data.pending.checks) || [],
      steps,
    };
  }

  function sourceValue(trace, last) {
    if (!last) return { outcome: "rewrite", failed: [] };
    const verdict = trace.verify || "";
    const failed = (trace.checks || []).filter((c) => !c.ok).map((c) => c.check);
    if (verdict === "not needed") return { outcome: "not_needed", failed: [] };
    if (verdict === "store-built") return { outcome: "store_built", failed: [] };
    if (verdict.startsWith("fell back")) return { outcome: "fallback", failed };
    return { outcome: failed.length ? "trimmed" : "passed", failed };
  }

  function eventsFromReply(data) {
    const trace = data.trace || {};
    const nodes = trace.nodes || [];
    const tools = trace.tools || [];
    const path = nodes.map((n) => n.node);
    const owner = [];
    let from = 0;
    for (const tool of tools) {
      const want = toolNode(tool, path);
      let i = path.findIndex((node, k) => k >= from && node === want);
      if (i < 0) i = path.lastIndexOf(want);
      owner.push(i);
      if (i >= 0) from = i;
    }
    const lastGate = path.lastIndexOf("gate");
    const verifies = path.filter((node) => node === "verify").length;
    const out = [];
    let at = 0;
    const push = (event, offset = 0) => out.push({ at: Math.round(at + offset), event });
    push({ type: "RUN_STARTED", threadId: "replay", runId: "replay" });
    let checked = 0;
    nodes.forEach((node, i) => {
      const ms = Number(node.ms) || 0;
      const early = Math.min(ms * 0.05, 40);
      push({ type: "STEP_STARTED", stepName: node.node });
      tools.forEach((tool, k) => {
        if (owner[k] !== i) return;
        const id = `replay_${k + 1}`;
        push({ type: "TOOL_CALL_START", toolCallId: id, toolCallName: tool.name, metadata: { kind: tool.kind || "tool" } }, early);
        push({ type: "TOOL_CALL_ARGS", toolCallId: id, delta: JSON.stringify(tool.args || {}) }, early);
        push({ type: "TOOL_CALL_END", toolCallId: id }, early);
        const content = typeof tool.result === "string" ? tool.result : JSON.stringify(tool.result);
        push({ type: "TOOL_CALL_RESULT", messageId: `result_${id}`, toolCallId: id, content, role: "tool" }, early);
      });
      if (i === lastGate) push({ type: "CUSTOM", name: "gate", value: gateValue(data) }, ms);
      if (node.node === "verify") push({ type: "CUSTOM", name: "source_check", value: sourceValue(trace, ++checked === verifies) }, ms);
      at += ms;
      push({ type: "STEP_FINISHED", stepName: node.node, metadata: { ms } });
    });
    const messageId = "msg_replay";
    push({ type: "TEXT_MESSAGE_START", messageId, role: "assistant" });
    push({ type: "TEXT_MESSAGE_CONTENT", messageId, delta: data.pending && data.lead ? data.lead : data.response || "" });
    push({ type: "TEXT_MESSAGE_END", messageId });
    push({ type: "RUN_FINISHED", threadId: "replay", runId: "replay", result: data });
    return out;
  }

  function playEvents(timed, onEvent, { instant = false } = {}) {
    if (instant) {
      for (const t of timed) onEvent(t.event);
      return () => {};
    }
    const timers = timed.map((t) => setTimeout(() => onEvent(t.event), t.at));
    return () => timers.forEach(clearTimeout);
  }

  const exported = { STATUS, stepId, statusFor, sseParser, readEvents, createRun, eventsFromReply, playEvents };
  root.Live = exported;
  if (typeof module !== "undefined" && module.exports) module.exports = exported;
})(typeof window !== "undefined" ? window : globalThis);
