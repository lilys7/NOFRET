import assert from "node:assert/strict";
import test from "node:test";

test("ready payload shape is documented", () => {
  const payload = {
    status: "ok",
    checks: { database: { status: "ok", detail: null } },
  };
  assert.equal(payload.status, "ok");
  assert.equal(payload.checks.database.status, "ok");
});
