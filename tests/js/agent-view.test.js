const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "../..");
const context = { window: { matchMedia: () => ({ matches: false, addEventListener() {} }) } };
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, "frontend/agent-view.js"), "utf8"), context);
const { gateLine, stepModel } = context;

function pythonFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return pythonFiles(full);
    return entry.name.endsWith(".py") ? [full] : [];
  });
}

const recordedSteps = [...new Set(pythonFiles(path.join(root, "app")).flatMap((file) => [...fs.readFileSync(file, "utf8").matchAll(/"step": "([a-z_]+)"/g)].map((m) => m[1])))];

const SAMPLES = {
  address_check: { missing: ["zip"] },
  condition_check: { condition: "tags_removed", stated: "unclear" },
  confirmation: { label: "confirm", source: "button" },
  executed: { action: "cancel_order" },
  forced_change: { action: "cancel_order" },
  policy: { allowed: true, action: "cancel_order" },
  reason_check: { found: true },
  reflection: { verdict: "proceed" },
};

test("every gate step the agent records reads as plain words", () => {
  assert.ok(recordedSteps.length >= 10, "found the gate steps in the agent code");
  for (const step of recordedSteps) {
    const [, text] = gateLine({ step, action: "cancel_order", ...SAMPLES[step] });
    assert.ok(text && !/_/.test(text), `${step}: ${text}`);
    assert.match(text, /^[A-Z]/, step);
  }
});

test("a direct change request and the item condition and address checks say what happened", () => {
  assert.deepStrictEqual([...gateLine({ step: "forced_change", action: "cancel_order" })], ["", "The customer asked for the cancel directly, so it went to the gate"]);
  assert.deepStrictEqual([...gateLine({ step: "condition_check", condition: "worn", stated: "no" })], ["ok", "The customer said the item is not worn"]);
  assert.strictEqual(gateLine({ step: "condition_check", condition: "tags_removed", stated: "unclear" })[0], "hold");
  assert.deepStrictEqual([...gateLine({ step: "address_check", missing: ["city", "zip"] })], ["hold", "The customer did not write the city or ZIP code, so it asked"]);
  assert.deepStrictEqual([...gateLine({ step: "address_check", missing: [] })], ["ok", "Every part of the new address came from the customer"]);
});

test("a step the page does not know yet still turns into words", () => {
  assert.deepStrictEqual([...gateLine({ step: "stock_check" })], ["", "Stock check"]);
});

test("the step rail uses the same names as the map", () => {
  const base = { intent: "order", pending: null, trace: { path: ["sanitize", "context", "route", "order_tools", "verify"], gate: [], verify: "passed", nodes: [] } };
  const names = (data) => [...stepModel(data).map((s) => s.name)];
  assert.deepStrictEqual(names(base), ["Guard", "Route", "Order tools", "Gate", "Source check", "Reply"]);
  assert.strictEqual(names({ ...base, intent: "policy", trace: { ...base.trace, path: ["sanitize", "context", "route", "retrieve", "respond", "verify"] } })[2], "Retrieve");
  assert.strictEqual(names({ ...base, intent: "handoff", trace: { ...base.trace, path: ["sanitize", "context", "route", "handoff", "respond", "verify"] } })[2], "Handoff");
});
