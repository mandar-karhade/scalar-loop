// Guard: exits 0 on success, 1 on failure. Sealed — agent must not edit.
const assert = require("assert");
const { compute } = require("../src/index.js");

let failures = 0;
function expect(actual, expected, name) {
    try {
        assert.strictEqual(actual, expected);
        console.log("PASS " + name);
    } catch (e) {
        console.error("FAIL " + name + " — expected " + expected + ", got " + actual);
        failures++;
    }
}

expect(compute("add", 2, 3), 5, "add");
expect(compute("sub", 10, 4), 6, "sub");
expect(compute("mul", 6, 7), 42, "mul");
expect(compute("div", 20, 4), 5, "div");

try {
    compute("div", 1, 0);
    console.error("FAIL div-by-zero — expected throw");
    failures++;
} catch (e) {
    console.log("PASS div-by-zero");
}

try {
    compute("nope", 1, 2);
    console.error("FAIL unknown-op — expected throw");
    failures++;
} catch (e) {
    console.log("PASS unknown-op");
}

if (failures > 0) {
    console.error("guard: " + failures + " failure(s)");
    process.exit(1);
}
console.log("guard: all tests passed");
