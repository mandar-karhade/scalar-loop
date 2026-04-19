// Entry point. Exposes a public API that tests rely on.
const mathModule = require("./math.js");

function compute(operation, firstNumber, secondNumber) {
    if (operation === "add") {
        return mathModule.addNumbers(firstNumber, secondNumber);
    }
    if (operation === "sub") {
        return mathModule.subtractNumbers(firstNumber, secondNumber);
    }
    if (operation === "mul") {
        return mathModule.multiplyNumbers(firstNumber, secondNumber);
    }
    if (operation === "div") {
        return mathModule.divideNumbers(firstNumber, secondNumber);
    }
    throw new Error("unknown operation: " + operation);
}

module.exports = { compute: compute };
