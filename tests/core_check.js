// Checks the pure JavaScript of the dashboard, scripts/dashboard/core.js, against the Python decoder.
// It is started by tests/test_dashboard_js.py, which prepares the cases with the Python code:
//
//     node tests/core_check.js CASES.json RAW_LOGS.json DECODED.csv
//
// Prints what does not agree and exits with 1, or prints one line and exits with 0.
"use strict";
const fs = require("fs");
const path = require("path");

const source = fs.readFileSync(path.join(__dirname, "..", "scripts", "dashboard", "core.js"), "utf8");
const names = "keccak256, asciiBytes, toChecksum, decodeLog, formatAmount, rawLogOf, DecodeError";
const core = new Function(source + "\nreturn {" + names + "};")();
const [casesFile, rawFile, csvFile] = process.argv.slice(2);
const cases = JSON.parse(fs.readFileSync(casesFile, "utf8"));
const failures = [];

function check(what, got, want) {
  if (got !== want) failures.push(what + ": got " + got + ", want " + want);
}

const bytesOf = (hex) => Uint8Array.from(hex.match(/../g) || [], (pair) => parseInt(pair, 16));

for (const [input, digest] of cases.keccak) {
  check("keccak256 of " + input.length / 2 + " bytes", core.keccak256(bytesOf(input)), digest);
}
for (const address of cases.addresses) {
  check("EIP-55 form of " + address.toLowerCase(), core.toChecksum(address.slice(2).toLowerCase()), address);
}
for (const [raw, decimals, text] of cases.amounts) {
  check("formatAmount(" + raw + ", " + decimals + ")", core.formatAmount(BigInt(raw), decimals), text);
}
for (const event of cases.events) {
  check("topics[0] of " + event.signature, "0x" + core.keccak256(core.asciiBytes(event.signature)), event.topic0);
}

// Every log that Python refuses must be refused here too, with DecodeError and not with a crash.
cases.broken.forEach(([why, log]) => {
  try {
    core.decodeLog(log, cases.events);
    failures.push("accepted a log that Python refuses (" + why + ")");
  } catch (error) {
    if (!(error instanceof core.DecodeError)) failures.push(why + ": " + error);
  }
});

// Every raw log decodes to its row of decoded.csv, and the row encodes back to the same raw log.
const rawLogs = JSON.parse(fs.readFileSync(rawFile, "utf8"));
const [header, ...lines] = fs.readFileSync(csvFile, "utf8").trim().split("\n").map((line) => line.split(","));
check("number of rows in decoded.csv", lines.length, rawLogs.length);
let agreed = 0;
rawLogs.forEach((log, index) => {
  const row = Object.fromEntries(header.map((column, i) => [column, lines[index][i]]));
  const {event, values} = core.decodeLog(log, cases.events);
  const decoded = {event: event.name, from: "", to: ""};
  for (const parameter of event.inputs) decoded[parameter.column] = String(values[parameter.name]);
  decoded.amount = core.formatAmount(BigInt(decoded.amount_raw), cases.decimals);
  const sameRow = ["event", "from", "to", "amount_raw", "amount"].every((column) => decoded[column] === row[column]);

  const back = core.rawLogOf({
    event: cases.events.findIndex((item) => item.name === row.event), from: row.from, to: row.to,
    amount: BigInt(row.amount_raw), block: Number(row.block), tx: row.tx_hash, logIndex: Number(row.log_index),
    time: log.blockTimestamp === undefined ? null : parseInt(log.blockTimestamp, 16),
  }, cases.events, log.address);
  const sameLog = Object.keys(back).every((key) => JSON.stringify(back[key]) === JSON.stringify(log[key]));
  if (sameRow && sameLog) agreed += 1;
  else if (failures.length < 5) {
    failures.push("log " + index + " (" + row.tx_hash + "): row agrees " + sameRow + ", raw log agrees " + sameLog);
  }
});
check("logs on which JavaScript and Python agree", agreed, rawLogs.length);

if (failures.length) {
  console.log(failures.join("\n"));
  process.exit(1);
}
console.log("core.js agrees with Python on " + rawLogs.length + " logs, refuses " + cases.broken.length + " broken ones");
