import assert from "node:assert/strict";
import test from "node:test";
import {webTestPython} from "./regression_python.mjs";

test("Backend integration requires an explicit absolute executable", () => {
  assert.throws(() => webTestPython(""), /Set YORIK_TEST_PYTHON/);
  assert.throws(() => webTestPython("python3"), /Set YORIK_TEST_PYTHON/);
  assert.throws(() => webTestPython("/nonexistent/yorik-test-python"));
  assert.throws(() => webTestPython("/"), /executable file/);
  assert.equal(webTestPython(process.execPath), process.execPath);
});
