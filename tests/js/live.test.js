const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { sseParser, readEvents, createRun, eventsFromReply, statusFor, stepId } = require("../../frontend/live.js");

const read = (file) => JSON.parse(fs.readFileSync(path.join(__dirname, file), "utf8"));
const streams = read("../e2e/streams.json").streams;
const fixtures = read("../e2e/fixtures.json");
const tour = read("../../frontend/data/tour.json");
const replies = [
  ...fixtures.map((f) => ({ name: `${f.flow} ${f.user_turn}`, data: f.response })),
  ...tour.turns.map((t, i) => ({ name: `tour ${i + 1}`, data: t.response })),
  ...Object.entries(streams).map(([name, s]) => ({ name: `stream ${name}`, data: s.events[s.events.length - 1].event.result })),
];

function wire(events) {
  return events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");
}

function parsed(chunks) {
  const out = [];
  const parser = sseParser((text) => out.push(text));
  for (const c of chunks) parser.push(c);
  return out;
}

function shape(e) {
  return [e.type, e.stepName || e.toolCallName || e.name || ""].join(" ").trim();
}

function collect(events) {
  const seen = { steps: [], done: [], tools: [], results: [], gate: [], source: [], text: null, result: null, error: null };
  const run = createRun({
    step: (id, raw) => seen.steps.push(raw),
    stepDone: (id, raw, ms) => seen.done.push([raw, ms]),
    tool: (c) => seen.tools.push(c),
    toolResult: (r) => seen.results.push(r),
    gate: (v) => seen.gate.push(v),
    sourceCheck: (v) => seen.source.push(v),
    text: (t) => (seen.text = t),
    finish: (r) => (seen.result = r),
    error: (e) => (seen.error = e),
  });
  for (const e of events) run.push(e);
  return { seen, run };
}

test("the parser reads events however the bytes are split", () => {
  const events = streams.track.events.map((e) => e.event);
  const text = wire(events);
  const whole = parsed([text]);
  assert.strictEqual(whole.length, events.length);
  for (const at of [1, 7, 64, 333, text.length - 1]) {
    assert.deepStrictEqual(parsed([text.slice(0, at), text.slice(at)]), whole, `split at ${at}`);
  }
  assert.deepStrictEqual(parsed(text.split("")), whole);
});

test("the parser handles CRLF, comments, other fields and data on several lines", () => {
  assert.deepStrictEqual(parsed([": ping\r\n\r\nevent: x\r\nid: 4\r\ndata: one\r\ndata:two\r\n\r\n", "data: three\n\n", "data: never ended\n"]), ["one\ntwo", "three"]);
});

test("reading a response body stops at the end and when told to", async () => {
  const events = streams.cancel.events.map((e) => e.event);
  const bytes = new TextEncoder().encode(wire(events));
  const body = (size) =>
    new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
        controller.close();
      },
    });
  const all = [];
  await readEvents(body(5), (e) => all.push(e.type));
  assert.deepStrictEqual(all, events.map((e) => e.type));
  const some = [];
  await readEvents(body(4096), (e) => {
    some.push(e.type);
    return e.type !== "STEP_STARTED";
  });
  assert.deepStrictEqual(some, ["RUN_STARTED", "STEP_STARTED"]);
});

for (const [name, stream] of Object.entries(streams)) {
  test(`the recorded ${name} stream comes through in order`, () => {
    const events = stream.events.map((e) => e.event);
    const result = events[events.length - 1].result;
    const { seen, run } = collect(events);
    assert.strictEqual(run.state, "done");
    assert.deepStrictEqual(seen.steps, result.trace.path);
    assert.deepStrictEqual(seen.done.map(([raw]) => raw), result.trace.path);
    assert.deepStrictEqual(seen.done.map(([, ms]) => ms), result.trace.nodes.map((n) => n.ms));
    assert.deepStrictEqual(seen.tools.map((t) => [t.name, t.kind]), result.trace.tools.map((t) => [t.name, t.kind]));
    assert.deepStrictEqual(seen.results.map((r) => r.result), result.trace.tools.map((t) => t.result));
    assert.strictEqual(seen.text, result.pending && result.lead ? result.lead : result.response);
    assert.deepStrictEqual(seen.result, result);
    assert.ok(seen.tools.every((t) => t.step === "order_tools" || t.step === "gate"));
  });

  test(`rebuilding the ${name} stream from its reply gives the same events`, () => {
    const events = stream.events.map((e) => e.event);
    const result = events[events.length - 1].result;
    const rebuilt = eventsFromReply(result).map((t) => t.event);
    assert.deepStrictEqual(rebuilt.map(shape), events.map(shape));
    const pick = (list, type, name) => list.filter((e) => e.type === type && e.name === name).map((e) => e.value);
    assert.deepStrictEqual(pick(rebuilt, "CUSTOM", "gate"), pick(events, "CUSTOM", "gate"));
    assert.deepStrictEqual(pick(rebuilt, "CUSTOM", "source_check"), pick(events, "CUSTOM", "source_check"));
    const args = (list) => list.filter((e) => e.type === "TOOL_CALL_ARGS").map((e) => JSON.parse(e.delta));
    assert.deepStrictEqual(args(rebuilt), args(events));
  });
}

test("every saved reply rebuilds into a run that walks its own path", () => {
  for (const { name, data } of replies) {
    const timed = eventsFromReply(data);
    const { seen, run } = collect(timed.map((t) => t.event));
    assert.strictEqual(run.state, "done", name);
    assert.deepStrictEqual(seen.steps, data.trace.path, name);
    assert.deepStrictEqual(seen.result, data, name);
    assert.strictEqual(seen.tools.length, data.trace.tools.length, name);
    for (const t of seen.tools) assert.ok(data.trace.path.map(stepId).includes(t.step), `${name}: ${t.name} ran outside its step`);
    for (let i = 1; i < timed.length; i++) assert.ok(timed[i].at >= timed[i - 1].at, `${name}: event ${i} goes back in time`);
    const total = data.trace.nodes.reduce((sum, n) => sum + n.ms, 0);
    assert.ok(Math.abs(timed[timed.length - 1].at - total) <= 1, name);
  }
});

test("a run must start with RUN_STARTED and stops at its end", () => {
  assert.throws(() => createRun({}).push({ type: "STEP_STARTED", stepName: "route" }), /began with STEP_STARTED/);
  const early = collect([{ type: "RUN_ERROR", message: "resting", code: "model_unavailable" }]);
  assert.strictEqual(early.seen.error.code, "model_unavailable");
  const late = collect([
    { type: "RUN_STARTED", threadId: "t", runId: "r" },
    { type: "RUN_ERROR", message: "resting", code: "model_unavailable" },
    { type: "STEP_STARTED", stepName: "route" },
    { type: "RUN_FINISHED", threadId: "t", runId: "r", result: {} },
  ]);
  assert.strictEqual(late.seen.error.code, "model_unavailable");
  assert.deepStrictEqual(late.seen.steps, []);
  assert.strictEqual(late.seen.result, null);
});

test("the status words come from the step and the order looked up", () => {
  assert.strictEqual(statusFor("route"), "Working out what you need");
  assert.strictEqual(statusFor("order_tools", { name: "get_order_status", args: { order_number: "1023" } }), "Looking up order #1023");
  assert.strictEqual(statusFor("order_tools", { name: "get_order_status", args: { order_number: "#1023" } }), "Looking up order #1023");
  assert.strictEqual(statusFor("gate"), "Checking the change against store policy");
  assert.strictEqual(statusFor("verify"), "Checking the reply against store records");
  assert.strictEqual(statusFor("something_new"), "Working on it");
  assert.strictEqual(stepId("sanitize"), "guard");
  assert.strictEqual(stepId("context"), "guard");
});
