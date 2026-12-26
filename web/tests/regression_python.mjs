import {accessSync, constants, statSync} from "node:fs";
import {isAbsolute} from "node:path";

// Never silently fall back to system Python for a Web Backend integration test.
export function webTestPython(value = process.env.YORIK_TEST_PYTHON) {
  if (!value || !isAbsolute(value)) {
    throw new Error("Set YORIK_TEST_PYTHON to the absolute Web Python executable; use web/tests/run_regression.sh");
  }
  accessSync(value, constants.X_OK);
  if (!statSync(value).isFile()) throw new Error("Web Python must be an executable file");
  return value;
}
