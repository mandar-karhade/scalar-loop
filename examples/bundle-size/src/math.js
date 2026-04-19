// Intentionally verbose — there's room to shrink this.
function addNumbers(firstNumber, secondNumber) {
    const theSum = firstNumber + secondNumber;
    return theSum;
}

function subtractNumbers(firstNumber, secondNumber) {
    const theDifference = firstNumber - secondNumber;
    return theDifference;
}

function multiplyNumbers(firstNumber, secondNumber) {
    const theProduct = firstNumber * secondNumber;
    return theProduct;
}

function divideNumbers(firstNumber, secondNumber) {
    if (secondNumber === 0) {
        throw new Error("division by zero");
    }
    const theQuotient = firstNumber / secondNumber;
    return theQuotient;
}

module.exports = {
    addNumbers: addNumbers,
    subtractNumbers: subtractNumbers,
    multiplyNumbers: multiplyNumbers,
    divideNumbers: divideNumbers,
};
