"use strict";
// Pure functions without access to the page: Keccak-256, EIP-55 and the same
// strict decoding rules as scripts/decode.py.
const MASK64 = (1n << 64n) - 1n;
const ROUND_CONSTANTS = [
  0x0000000000000001n, 0x0000000000008082n, 0x800000000000808an, 0x8000000080008000n,
  0x000000000000808bn, 0x0000000080000001n, 0x8000000080008081n, 0x8000000000008009n,
  0x000000000000008an, 0x0000000000000088n, 0x0000000080008009n, 0x000000008000000an,
  0x000000008000808bn, 0x800000000000008bn, 0x8000000000008089n, 0x8000000000008003n,
  0x8000000000008002n, 0x8000000000000080n, 0x000000000000800an, 0x800000008000000an,
  0x8000000080008081n, 0x8000000000008080n, 0x0000000080000001n, 0x8000000080008008n,
];
const ROTATIONS = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]];

class DecodeError extends Error {}

function rotateLeft(lane, shift) {
  return shift === 0 ? lane : ((lane << BigInt(shift)) | (lane >> BigInt(64 - shift))) & MASK64;
}

function permute(a) {
  for (const constant of ROUND_CONSTANTS) {
    const c = a.map((column) => column[0] ^ column[1] ^ column[2] ^ column[3] ^ column[4]);
    const d = c.map((_, x) => c[(x + 4) % 5] ^ rotateLeft(c[(x + 1) % 5], 1));
    a = a.map((column, x) => column.map((lane) => lane ^ d[x]));
    const b = Array.from({length: 5}, () => new Array(5).fill(0n));
    for (let x = 0; x < 5; x++) {
      for (let y = 0; y < 5; y++) b[y][(2 * x + 3 * y) % 5] = rotateLeft(a[x][y], ROTATIONS[x][y]);
    }
    a = b.map((column, x) => column.map((lane, y) => lane ^ (~b[(x + 1) % 5][y] & MASK64 & b[(x + 2) % 5][y])));
    a[0][0] ^= constant;
  }
  return a;
}

// Keccak-256 of a Uint8Array as 64 hex digits. The padding byte 0x01 is what
// makes it Keccak and not SHA-3.
function keccak256(bytes) {
  const rate = 136;
  const padded = new Uint8Array(Math.ceil((bytes.length + 1) / rate) * rate);
  padded.set(bytes);
  padded[bytes.length] = 0x01;
  padded[padded.length - 1] |= 0x80;
  let state = Array.from({length: 5}, () => new Array(5).fill(0n));
  for (let offset = 0; offset < padded.length; offset += rate) {
    for (let i = 0; i < rate / 8; i++) {
      let lane = 0n;
      for (let byte = 7; byte >= 0; byte--) lane = (lane << 8n) | BigInt(padded[offset + 8 * i + byte]);
      state[i % 5][Math.floor(i / 5)] ^= lane;
    }
    state = permute(state);
  }
  let hex = "";
  for (let i = 0; i < 4; i++) {
    for (let byte = 0; byte < 8; byte++) {
      hex += Number((state[i][0] >> BigInt(8 * byte)) & 0xffn).toString(16).padStart(2, "0");
    }
  }
  return hex;
}

function asciiBytes(text) {
  return Uint8Array.from(text, (char) => char.charCodeAt(0));
}

// EIP-55: a letter is upper-cased when the matching hex digit of keccak256(lowercase address) is 8 or more.
function toChecksum(body) {
  const lower = body.toLowerCase();
  const digest = keccak256(asciiBytes(lower));
  let result = "0x";
  for (let i = 0; i < 40; i++) result += parseInt(digest[i], 16) >= 8 ? lower[i].toUpperCase() : lower[i];
  return result;
}

function splitWords(value, what) {
  if (typeof value !== "string" || !value.startsWith("0x")) throw new DecodeError(what + ": нет префикса 0x");
  const body = value.slice(2);
  if (body.length % 64 !== 0 || !/^[0-9a-fA-F]*$/.test(body)) {
    throw new DecodeError(what + ": это не целое число 32-байтных слов в hex");
  }
  const words = [];
  for (let i = 0; i < body.length; i += 64) words.push(body.slice(i, i + 64));
  return words;
}

function decodeWord(type, word) {
  if (type === "address") {
    if (!word.startsWith("0".repeat(24))) throw new DecodeError("старшие 12 байт адреса не нулевые: 0x" + word);
    return toChecksum(word.slice(24));
  }
  const value = BigInt("0x" + word);
  if (value >> BigInt(type.slice(4)) !== 0n) throw new DecodeError("значение не помещается в " + type + ": 0x" + word);
  return value;
}

// Returns {event, values}: topics[0] selects the event, indexed parameters come
// from topics[1:], the others from data, both in the order of the ABI.
function decodeLog(log, abi) {
  if (log === null || typeof log !== "object" || Array.isArray(log)) throw new DecodeError("лог должен быть объектом JSON");
  if (!Array.isArray(log.topics) || log.topics.length === 0) {
    throw new DecodeError("нет topics: анонимные события не поддерживаются");
  }
  const topicWords = log.topics.map((topic) => {
    const words = splitWords(topic, "topic");
    if (words.length !== 1) throw new DecodeError("topic должен быть длиной ровно 32 байта: " + topic);
    return words[0];
  });
  const topic0 = "0x" + topicWords[0].toLowerCase();
  const event = abi.find((item) => item.topic0 === topic0);
  if (!event) throw new DecodeError("topics[0] " + topic0 + " нет в ABI: такого события декодер не знает");
  const indexed = event.inputs.filter((parameter) => parameter.indexed);
  const plain = event.inputs.filter((parameter) => !parameter.indexed);
  if (log.data === undefined) throw new DecodeError("нет поля data");
  const dataWords = splitWords(log.data, "data");
  if (topicWords.length - 1 !== indexed.length) {
    throw new DecodeError(event.name + ": в ABI indexed-параметров " + indexed.length + ", а тем в логе " + (topicWords.length - 1));
  }
  if (dataWords.length !== plain.length) {
    throw new DecodeError(event.name + ": data должна быть длиной " + 32 * plain.length + " байт, а здесь " + 32 * dataWords.length);
  }
  const words = topicWords.slice(1).concat(dataWords);
  const values = {};
  indexed.concat(plain).forEach((parameter, i) => {
    values[parameter.name] = decodeWord(parameter.type, words[i]);
  });
  return {event, values};
}

// Exact decimal form of raw / 10**decimals, digits only, no floating point.
function formatAmount(raw, decimals) {
  if (raw < 0n) return "-" + formatAmount(-raw, decimals);
  if (decimals === 0) return raw.toString();
  const base = 10n ** BigInt(decimals);
  const fraction = (raw % base).toString().padStart(decimals, "0").replace(/0+$/, "");
  return (raw / base).toString() + (fraction ? "." + fraction : "");
}

// The inverse of decoding: the raw log a row of the table came from.
function rawLogOf(row, abi, contract) {
  const event = abi[row.event];
  const topics = [event.topic0];
  let data = "0x";
  for (const parameter of event.inputs) {
    const word = parameter.column === "amount_raw"
      ? row.amount.toString(16).padStart(64, "0")
      : "0".repeat(24) + row[parameter.column].slice(2).toLowerCase();
    if (parameter.indexed) topics.push("0x" + word); else data += word;
  }
  const log = {address: contract.toLowerCase(), topics, data, blockNumber: "0x" + row.block.toString(16)};
  if (row.time !== null) log.blockTimestamp = "0x" + row.time.toString(16);
  log.transactionHash = row.tx;
  log.logIndex = "0x" + row.logIndex.toString(16);
  return log;
}
