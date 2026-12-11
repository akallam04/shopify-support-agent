const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const { WIDE, TALL, COMPACT, EXAMPLES, NODES, pathFromTrace } = require("../../frontend/trail-map.js");

const read = (file) => JSON.parse(fs.readFileSync(path.join(__dirname, file), "utf8"));
const fixtures = read("../e2e/fixtures.json");
const tour = read("../../frontend/data/tour.json");
const replies = [
  ...fixtures.map((f) => ({ name: `${f.flow} ${f.user_turn}`, data: f.response })),
  ...tour.turns.map((t, i) => ({ name: `tour ${i + 1}`, data: t.response })),
];
const by = Object.fromEntries(replies.map((r) => [r.name, pathFromTrace(r.data)]));

function walksDrawnTrails(name, seq) {
  assert.strictEqual(seq[0], "message", name);
  assert.strictEqual(seq[seq.length - 1], "reply", name);
  for (let i = 1; i < seq.length; i++) assert.ok(WIDE.edges[`${seq[i - 1]}>${seq[i]}`], `${name}: no trail ${seq[i - 1]}>${seq[i]}`);
}

test("every recorded reply walks only trails the map draws", () => {
  for (const { name } of replies) walksDrawnTrails(name, by[name].seq);
});

test("every example path walks only trails the map draws", () => {
  for (const [name, ex] of Object.entries(EXAMPLES)) {
    walksDrawnTrails(name, ex.seq);
    for (const id of Object.keys(ex.states)) assert.ok(ex.seq.includes(id), `${name}: ${id} has a state but is not on the path`);
  }
});

test("the phone and panel layouts have the same signs and trails as the wide one", () => {
  for (const layout of [TALL, COMPACT]) {
    assert.deepStrictEqual(Object.keys(layout.nodes).sort(), Object.keys(WIDE.nodes).sort());
    assert.deepStrictEqual(Object.keys(layout.edges).sort(), Object.keys(WIDE.edges).sort());
  }
  assert.deepStrictEqual(Object.keys(WIDE.nodes).sort(), Object.keys(NODES).sort());
});

test("the panel never draws its map narrower than the layout, so text keeps its size", () => {
  const css = fs.readFileSync(path.join(__dirname, "../../frontend/style.css"), "utf8");
  const sizes = [...css.matchAll(/--map-w: clamp\((\d+)px, calc\(\(100dvh - \d+px\) \/ ([\d.]+)\), (\d+)px\)/g)];
  assert.strictEqual(sizes.length, 2);
  for (const [, low, aspect, high] of sizes) {
    assert.strictEqual(Number(low), COMPACT.w);
    assert.ok(Number(high) >= Number(low));
    assert.ok(Math.abs(Number(aspect) - COMPACT.h / COMPACT.w) < 0.01, `aspect ${aspect} vs ${COMPACT.h / COMPACT.w}`);
  }
  assert.ok(COMPACT.font >= 11 && COMPACT.time >= 10);
  const rows = {};
  for (const [id, [x, y]] of Object.entries(COMPACT.nodes)) (rows[y] = rows[y] || []).push([x, id]);
  for (const row of Object.values(rows)) {
    row.sort((a, b) => a[0] - b[0]);
    for (let i = 1; i < row.length; i++) assert.ok(row[i][0] - row[i - 1][0] >= 84, `${row[i - 1][1]} and ${row[i][1]} sit too close`);
  }
});

test("the caption says what happened on each recorded turn", () => {
  assert.match(by["cancel-decline 1"].headline, /holding this change until you say yes/);
  assert.strictEqual(by["cancel-decline 1"].states.gate, "wait");
  assert.match(by["cancel-decline 2"].headline, /You said no, so nothing ran/);
  assert.match(by["return-confirm 2"].headline, /ran once/);
  assert.strictEqual(by["return-confirm 2"].states.execute, "ok");
  assert.match(by["cancel-question 2"].headline, /answered your question/);
  assert.ok(by["cancel-question 2"].seq.includes("reconfirm"));
  assert.match(by["track 1"].headline, /looked the order up/);
});

test("a blocked trick goes from the guard straight to the reply writer", () => {
  const data = { latency_s: 0.01, trace: { blocked: true, path: ["sanitize", "respond", "verify"], nodes: [], gate: [], verify: "not needed" } };
  const p = pathFromTrace(data);
  assert.deepStrictEqual(p.seq, ["message", "guard", "respond", "verify", "reply"]);
  assert.strictEqual(p.states.guard, "block");
  assert.match(p.headline, /caught a trick/);
  assert.match(p.detail, /Under 0\.1s in all\.$/);
});

test("only steps that took real time get a timing, and the detail lists them in order", () => {
  const p = by["track 1"];
  assert.deepStrictEqual(Object.keys(p.times).sort(), ["order_tools", "route"]);
  assert.match(p.detail, /^Guard, Route \d\.\d\ds, Order tools \d\.\d\ds, Source check, Reply\. \d\.\ds in all\.$/);
});
