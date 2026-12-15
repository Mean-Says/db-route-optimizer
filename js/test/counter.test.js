import assert from "node:assert/strict";
import { test } from "node:test";
import { createTracker, QueryBudgetExceeded, trackKnex, trackPrisma, trackTypeorm } from "../dist/index.js";

const nPlusOne = (record) => {
  record("SELECT id FROM posts LIMIT 3");
  for (const id of [1, 2, 3]) record(`SELECT * FROM comments WHERE post_id = $1 /* ${id} */`);
};

test("counts and fingerprints repeated statements", async () => {
  const t = createTracker();
  const qc = await t.count(() => nPlusOne(t.record));
  assert.equal(qc.total, 4);
  assert.deepEqual(qc.byType, { SELECT: 4 });
  assert.throws(() => qc.assertMax(2), (e) => {
    assert.ok(e instanceof QueryBudgetExceeded);
    assert.match(e.message, /got 4\. likely N\+1: \["3x SELECT \* FROM comments WHERE post_id = \?/);
    return true;
  });
  qc.assertMax(4);
});

test("returns the block result and stops counting after it", async () => {
  const t = createTracker();
  const qc = await t.count(async () => { t.record("SELECT 1"); return 42; });
  t.record("SELECT 2");
  assert.equal(qc.result, 42);
  assert.equal(qc.total, 1);
});

test("stops counting when the block throws", async () => {
  const t = createTracker();
  await assert.rejects(t.count(() => { throw new Error("boom"); }), /boom/);
  t.record("SELECT 1");
});

test("prisma adapter listens to query events", async () => {
  let cb;
  const prisma = { $on: (_e, fn) => { cb = fn; } };
  const t = trackPrisma(prisma);
  const qc = await t.count(() => { cb({ query: "SELECT 1" }); cb({ query: "SELECT 2" }); });
  assert.equal(qc.total, 2);
});

test("typeorm adapter wraps logQuery and still calls the original", async () => {
  const seen = [];
  const ds = { logger: { logQuery: (q) => seen.push(q) } };
  const t = trackTypeorm(ds);
  const qc = await t.count(() => ds.logger.logQuery("SELECT 1", []));
  assert.equal(qc.total, 1);
  assert.deepEqual(seen, ["SELECT 1"]);
});

test("knex adapter listens to query events", async () => {
  let cb;
  const t = trackKnex({ on: (_e, fn) => { cb = fn; } });
  const qc = await t.count(() => cb({ sql: "select 1" }));
  assert.equal(qc.total, 1);
});
