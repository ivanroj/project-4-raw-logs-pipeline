"""Decodes raw event logs by ABI: raw_logs.json -> decoded.csv and summary.json.

Input:   DATA_DIR/raw_logs.json  - output of `cast logs --json`, see fetch_logs.sh
Output:  DATA_DIR/decoded.csv    - one row per log
         DATA_DIR/summary.json   - the figures quoted in README.md
         DATA_DIR/logs.sqlite    - the same table for SQL, only with --sqlite

Standard library only, no network. Parameters come from config.env.
"""

import argparse
import csv
import io
import json
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from keccak import keccak256

ROOT = Path(__file__).resolve().parent.parent
INTEGER_KEYS = ("CHAIN_ID", "ANVIL_PORT", "FROM_BLOCK", "TO_BLOCK", "TOKEN_DECIMALS")
CONFIG_KEYS = INTEGER_KEYS + (
    "CONTRACT", "ABI_FILE", "FROM_PARAMS", "TO_PARAMS", "AMOUNT_PARAMS", "DATA_DIR", "REPORT_DIR",
)
CSV_COLUMNS = ("block", "timestamp_utc", "tx_hash", "log_index", "event", "from", "to", "amount_raw", "amount")
MAX_UINT256 = 2**256 - 1
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


class DecodeError(ValueError):
    """A raw log does not match the ABI or the expected shape."""


class UnknownEventError(DecodeError):
    """topic0 of a log is not among the events of the ABI."""

    def __init__(self, topic0):
        super().__init__(f"topic0 {topic0} is not in the ABI")
        self.topic0 = topic0


# --- configuration -----------------------------------------------------------


def load_config(environ=None):
    """Returns the parameters as strings: environment > config.local.env > config.env.

    Checks the ones the Python scripts read (CONFIG_KEYS); the rest belong to the bash scripts.
    """
    environ = os.environ if environ is None else environ
    config = {}
    for name in ("config.env", "config.local.env"):
        path = ROOT / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator:
                raise ValueError(f"{name}: cannot parse line: {line}")
            config[key] = value
    config.update({key: environ[key] for key in config if key in environ})
    missing = [key for key in CONFIG_KEYS if key not in config]
    if missing:
        raise ValueError(f"missing in config.env: {', '.join(missing)}")
    for key in INTEGER_KEYS:
        if not config[key].isdigit():
            raise ValueError(f"{key} must be a whole number, got {config[key]!r}")
    to_checksum_address(config["CONTRACT"])
    return config


def column_by_parameter(config):
    """Maps ABI parameter names to CSV columns, e.g. {"src": "from", "dst": "to", "wad": "amount_raw"}."""
    mapping = {}
    for key, column in (("FROM_PARAMS", "from"), ("TO_PARAMS", "to"), ("AMOUNT_PARAMS", "amount_raw")):
        for name in config[key].split(","):
            name = name.strip()
            if name in mapping:
                raise ValueError(f"parameter {name!r} is listed twice in FROM_PARAMS, TO_PARAMS, AMOUNT_PARAMS")
            if name:
                mapping[name] = column
    return mapping


# --- ABI -----------------------------------------------------------------------


def is_uint(abi_type):
    bits = abi_type[4:]
    return abi_type.startswith("uint") and bits.isdigit() and 8 <= int(bits) <= 256 and int(bits) % 8 == 0


def load_events(abi_path, columns):
    """Reads the events of a JSON ABI and returns {topic0: event}.

    topic0 is keccak256 of the canonical signature: the event name and the
    parameter types only, e.g. Transfer(address,address,uint256). Every
    parameter must feed a CSV column; only address and uintN are supported,
    so each parameter takes exactly one 32-byte word.
    """
    with open(abi_path, encoding="utf-8") as file:
        abi = json.load(file)
    events = {}
    for entry in abi:
        if entry.get("type") != "event":
            continue
        name = entry["name"]
        if entry.get("anonymous"):
            raise ValueError(f"{name}: anonymous events have no topic0 and are not supported")
        inputs = []
        for item in entry["inputs"]:
            abi_type = "uint256" if item["type"] == "uint" else item["type"]
            column = columns.get(item["name"])
            if column is None:
                raise ValueError(
                    f"{name}: parameter {item['name']!r} is not mapped to a CSV column "
                    "(FROM_PARAMS, TO_PARAMS, AMOUNT_PARAMS in config.env)"
                )
            if not (is_uint(abi_type) if column == "amount_raw" else abi_type == "address"):
                raise ValueError(f"{name}: type {abi_type} of {item['name']!r} cannot fill the column {column!r}")
            inputs.append({"name": item["name"], "type": abi_type, "indexed": bool(item["indexed"]), "column": column})
        used = [parameter["column"] for parameter in inputs]
        if len(set(used)) != len(used) or "amount_raw" not in used:
            raise ValueError(f"{name}: an event needs one amount parameter and at most one from and one to")
        signature = f"{name}({','.join(parameter['type'] for parameter in inputs)})"
        topic0 = "0x" + keccak256(signature.encode("ascii")).hex()
        events[topic0] = {"name": name, "signature": signature, "topic0": topic0, "inputs": inputs}
    if not events:
        raise ValueError(f"{abi_path}: no events in the ABI")
    return events


# --- decoding ------------------------------------------------------------------


@lru_cache(maxsize=None)
def to_checksum_address(address):
    """EIP-55: a letter is upper-cased when the matching hex digit of keccak256(lowercase address) is 8 or more."""
    body = address[2:].lower()
    if not address.startswith("0x") or len(body) != 40 or not HEX_DIGITS.issuperset(body):
        raise DecodeError(f"not an address: {address!r}")
    digest = keccak256(body.encode("ascii")).hex()
    return "0x" + "".join(char.upper() if int(digit, 16) >= 8 else char for char, digit in zip(body, digest))


def split_words(value, what):
    """Splits 0x-prefixed hex into 32-byte words, 64 hex digits each."""
    if not isinstance(value, str) or not value.startswith("0x"):
        raise DecodeError(f"{what} is not 0x-prefixed hex: {value!r}")
    body = value[2:]
    if len(body) % 64 or not HEX_DIGITS.issuperset(body):
        raise DecodeError(f"{what} is not a whole number of 32-byte words: {value!r}")
    return [body[i:i + 64] for i in range(0, len(body), 64)]


def single_word(value, what):
    words = split_words(value, what)
    if len(words) != 1:
        raise DecodeError(f"{what} is not 32 bytes long: {value!r}")
    return words[0]


def hex_to_int(value, what):
    is_hex = isinstance(value, str) and value.startswith("0x") and len(value) > 2 and HEX_DIGITS.issuperset(value[2:])
    if not is_hex:
        raise DecodeError(f"{what} is not a hex number: {value!r}")
    return int(value, 16)


def decode_word(abi_type, word):
    """Decodes one 32-byte word: address -> EIP-55 string, uintN -> int."""
    if abi_type == "address":
        if word[:24] != "0" * 24:
            raise DecodeError(f"address word has non-zero upper 12 bytes: 0x{word}")
        return to_checksum_address("0x" + word[24:])
    number = int(word, 16)
    if number >> int(abi_type[4:]):
        raise DecodeError(f"value does not fit into {abi_type}: 0x{word}")
    return number


def decode_log(log, events):
    """Returns (event, values) for a raw log; values maps parameter names to decoded values.

    topics[0] selects the event. Indexed parameters are read from topics[1:],
    the others from data, both in the order of the ABI.
    """
    topics = log["topics"]
    if not isinstance(topics, list) or not topics:
        raise DecodeError("no topics: anonymous events are not supported")
    topic_words = [single_word(topic, "topic") for topic in topics]
    topic0 = "0x" + topic_words[0].lower()
    event = events.get(topic0)
    if event is None:
        raise UnknownEventError(topic0)
    indexed = [parameter for parameter in event["inputs"] if parameter["indexed"]]
    plain = [parameter for parameter in event["inputs"] if not parameter["indexed"]]
    data_words = split_words(log["data"], "data")
    if len(topic_words) - 1 != len(indexed):
        raise DecodeError(
            f"{event['name']}: the ABI has {len(indexed)} indexed parameters, the log has {len(topic_words) - 1} topics"
        )
    if len(data_words) != len(plain):
        raise DecodeError(f"{event['name']}: data must be {32 * len(plain)} bytes long, got {32 * len(data_words)}")
    values = {}
    for parameter, word in zip(indexed + plain, topic_words[1:] + data_words):
        values[parameter["name"]] = decode_word(parameter["type"], word)
    return event, values


def format_amount(raw, decimals):
    """Exact decimal form of raw / 10**decimals without float: (4000000000000000, 18) -> '0.004'.

    A negative number (a balance that went down) keeps its sign: (-13800000000000000, 18) -> '-0.0138'.
    """
    if raw < 0:
        return "-" + format_amount(-raw, decimals)
    if decimals == 0:
        return str(raw)
    whole, fraction = divmod(raw, 10**decimals)
    return f"{whole}.{fraction:0{decimals}d}".rstrip("0").rstrip(".")


def format_timestamp(log):
    """blockTimestamp -> 2026-11-27T00:41:48Z; empty when the RPC did not send this optional field."""
    if log.get("blockTimestamp") is None:
        return ""
    seconds = hex_to_int(log["blockTimestamp"], "blockTimestamp")
    return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_to_row(log, events, decimals):
    """Turns one raw log into a CSV row: a dict with the keys of CSV_COLUMNS."""
    event, values = decode_log(log, events)
    row = {
        "block": hex_to_int(log["blockNumber"], "blockNumber"),
        "timestamp_utc": format_timestamp(log),
        "tx_hash": "0x" + single_word(log["transactionHash"], "transactionHash"),
        "log_index": hex_to_int(log["logIndex"], "logIndex"),
        "event": event["name"],
        "from": "",
        "to": "",
    }
    for parameter in event["inputs"]:
        row[parameter["column"]] = values[parameter["name"]]
    row["amount"] = format_amount(row["amount_raw"], decimals)
    return row


def decode_logs(raw_logs, events, config):
    """Decodes every log and returns the rows sorted by (block, log_index).

    Strict: a log that is foreign, out of range, duplicated, malformed or of
    an event missing from the ABI raises DecodeError. Nothing is skipped.
    """
    contract = config["CONTRACT"].lower()
    first_block, last_block = int(config["FROM_BLOCK"]), int(config["TO_BLOCK"])
    decimals = int(config["TOKEN_DECIMALS"])
    if not isinstance(raw_logs, list) or not raw_logs:
        raise DecodeError("raw logs must be a non-empty JSON array")
    rows, seen, unknown = [], set(), Counter()
    for position, log in enumerate(raw_logs):
        try:
            if not isinstance(log, dict):
                raise DecodeError("not a JSON object")
            if str(log["address"]).lower() != contract:
                raise DecodeError(f"emitted by {log['address']}, not by CONTRACT {config['CONTRACT']}")
            if log.get("removed"):
                raise DecodeError("marked as removed by a chain reorganisation")
            row = log_to_row(log, events, decimals)
            key = (row["block"], row["log_index"])
            if not first_block <= row["block"] <= last_block:
                raise DecodeError(f"block {row['block']} is outside {first_block}..{last_block}")
            if key in seen:
                raise DecodeError(f"second log with block {key[0]} and logIndex {key[1]}")
        except UnknownEventError as error:
            unknown[error.topic0] += 1
            continue
        except KeyError as error:
            raise DecodeError(f"log #{position}: field {error} is missing") from None
        except DecodeError as error:
            raise DecodeError(f"log #{position}: {error}") from None
        seen.add(key)
        rows.append(row)
    if unknown:
        listing = ", ".join(f"{topic0} x{count}" for topic0, count in sorted(unknown.items()))
        raise DecodeError(f"{sum(unknown.values())} logs have a topic0 that is not in the ABI: {listing}")
    rows.sort(key=lambda row: (row["block"], row["log_index"]))
    return rows


# --- outputs -------------------------------------------------------------------


def csv_text(rows):
    """The table as CSV text: comma, LF line ends, big numbers as plain digits."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    writer.writerows([row[column] for column in CSV_COLUMNS] for row in rows)
    return buffer.getvalue()


def read_rows(path):
    """Reads the table back from CSV; block, log_index and amount_raw become integers again."""
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        for column in ("block", "log_index", "amount_raw"):
            row[column] = int(row[column])
    return rows


def count_addresses(rows):
    """Returns [(address, logs)], the most active first.

    An address takes part in a log when it stands in `from` or in `to`;
    standing in both places of one log counts once. Ties go by lowercase address.
    """
    counter = Counter()
    for row in rows:
        counter.update({row["from"], row["to"]} - {""})
    return sorted(counter.items(), key=lambda item: (-item[1], item[0].lower()))


def percent(part, whole):
    return round(100 * part / whole, 1)


def summary_parameters(config):
    return {
        "chain_id": int(config["CHAIN_ID"]),
        "contract": to_checksum_address(config["CONTRACT"]),
        "from_block": int(config["FROM_BLOCK"]),
        "to_block": int(config["TO_BLOCK"]),
        "abi_file": config["ABI_FILE"],
        "token_decimals": int(config["TOKEN_DECIMALS"]),
    }


def build_summary(rows, config):
    """Collects the figures the README is built on.

    Sums in wei are strings: they are far above 2**53, the limit up to which
    JSON numbers stay exact in most parsers. unknown_topic0 is always 0 here,
    because decode_logs refuses logs of events that are not in the ABI.
    """
    decimals = int(config["TOKEN_DECIMALS"])
    total = len(rows)
    addresses = count_addresses(rows)

    events = []
    event_counts = Counter(row["event"] for row in rows)
    for name, logs in sorted(event_counts.items(), key=lambda item: (-item[1], item[0])):
        amounts = sorted(row["amount_raw"] for row in rows if row["event"] == name)
        events.append({
            "event": name,
            "logs": logs,
            "share_percent": percent(logs, total),
            "amount_raw_sum": str(sum(amounts)),
            "amount_sum": format_amount(sum(amounts), decimals),
            "amount_median": format_amount(amounts[(logs - 1) // 2], decimals),
            "amount_max": format_amount(amounts[-1], decimals),
            "zero_amounts": amounts.count(0),
            "max_uint256_amounts": amounts.count(MAX_UINT256),
        })

    places = Counter((row["event"], column, row[column]) for row in rows for column in ("from", "to"))
    top_addresses = []
    for address, logs in addresses[:10]:
        roles = {}
        for item in events:
            counts = {column: places[item["event"], column, address] for column in ("from", "to")}
            if any(counts.values()):
                roles[item["event"]] = {column: count for column, count in counts.items() if count}
        top_addresses.append({"address": address, "logs": logs, "share_percent": percent(logs, total), "roles": roles})

    top5 = {address for address, _ in addresses[:5]}
    logs_with_top5 = sum(1 for row in rows if row["from"] in top5 or row["to"] in top5)
    pairs = Counter((row["event"], row["from"], row["to"]) for row in rows if row["from"] and row["to"])
    top_pairs = sorted(pairs.items(), key=lambda item: (-item[1], item[0]))[:5]
    logs_per_transaction = Counter(Counter(row["tx_hash"] for row in rows).values())
    hours = Counter(row["timestamp_utc"][:13] for row in rows if row["timestamp_utc"])

    def log_reference(row):
        return {key: row[key] for key in ("block", "log_index", "timestamp_utc", "tx_hash")}

    return {
        "parameters": summary_parameters(config),
        "totals": {
            "logs": total,
            "unknown_topic0": 0,
            "transactions": len({row["tx_hash"] for row in rows}),
            "blocks_in_range": int(config["TO_BLOCK"]) - int(config["FROM_BLOCK"]) + 1,
            "blocks_with_logs": len({row["block"] for row in rows}),
            "unique_addresses": len(addresses),
            "addresses_with_one_log": sum(1 for _, logs in addresses if logs == 1),
            "logs_with_top5_addresses": logs_with_top5,
            "logs_with_top5_addresses_percent": percent(logs_with_top5, total),
        },
        "first_log": log_reference(rows[0]),
        "last_log": log_reference(rows[-1]),
        "events": events,
        "top_addresses": top_addresses,
        "top_pairs": [
            {"event": event, "from": sender, "to": receiver, "logs": logs}
            for (event, sender, receiver), logs in top_pairs
        ],
        "transactions_by_log_count": [
            {"logs": logs, "transactions": count} for logs, count in sorted(logs_per_transaction.items())
        ],
        "logs_by_hour_utc": [{"hour": hour, "logs": logs} for hour, logs in sorted(hours.items())],
    }


def json_text(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_text(path, text):
    """Writes UTF-8 without BOM and without newline translation: the same bytes on every OS."""
    with open(path, "w", encoding="utf-8", newline="") as file:
        file.write(text)


def write_sqlite(rows, path):
    """Builds a database with one table `logs` that mirrors the CSV.

    amount_raw and amount are TEXT: a uint256 does not fit into the 64-bit
    INTEGER of SQLite. Empty from / to become NULL.
    """
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(str(path))
    with connection:
        connection.execute(
            "CREATE TABLE logs ("
            " block INTEGER NOT NULL, timestamp_utc TEXT, tx_hash TEXT NOT NULL, log_index INTEGER NOT NULL,"
            " event TEXT NOT NULL, from_address TEXT, to_address TEXT, amount_raw TEXT NOT NULL, amount TEXT NOT NULL,"
            " PRIMARY KEY (block, log_index))"
        )
        connection.executemany(
            "INSERT INTO logs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (row["block"], row["timestamp_utc"] or None, row["tx_hash"], row["log_index"], row["event"],
                 row["from"] or None, row["to"] or None, str(row["amount_raw"]), row["amount"])
                for row in rows
            ],
        )
    connection.close()


def main():
    parser = argparse.ArgumentParser(description="Decode DATA_DIR/raw_logs.json into decoded.csv and summary.json.")
    parser.add_argument("--sqlite", action="store_true", help="also build DATA_DIR/logs.sqlite")
    arguments = parser.parse_args()

    config = load_config()
    data_dir = ROOT / config["DATA_DIR"]
    raw_path = data_dir / "raw_logs.json"
    if not raw_path.exists():
        raise ValueError(f"{raw_path} not found: run scripts/fetch_logs.sh first")
    events = load_events(ROOT / config["ABI_FILE"], column_by_parameter(config))
    with open(raw_path, encoding="utf-8") as file:
        raw_logs = json.load(file)
    rows = decode_logs(raw_logs, events, config)
    summary = build_summary(rows, config)
    write_text(data_dir / "decoded.csv", csv_text(rows))
    write_text(data_dir / "summary.json", json_text(summary))

    totals = summary["totals"]
    by_event = ", ".join(f"{item['event']} {item['logs']}" for item in summary["events"])
    print(f"[decode] {totals['logs']} logs: {by_event}")
    print(
        f"[decode] {totals['unique_addresses']} unique addresses, {totals['transactions']} transactions, "
        f"{totals['blocks_with_logs']} blocks with logs"
    )
    print(f"[decode] saved {config['DATA_DIR']}/decoded.csv and {config['DATA_DIR']}/summary.json")
    if arguments.sqlite:
        write_sqlite(rows, data_dir / "logs.sqlite")
        print(f"[decode] saved {config['DATA_DIR']}/logs.sqlite")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        sys.exit(f"ERROR: {error}")
