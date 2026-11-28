"""Checks decoded.csv against the chain through the local Anvil fork.

1. ETH held by the contract: balance(TO_BLOCK) - balance(FROM_BLOCK - 1)
   must equal sum(Deposit) - sum(Withdrawal).
2. Token balances of the most active addresses: balanceOf(TO_BLOCK) -
   balanceOf(FROM_BLOCK - 1) must equal incoming minus outgoing amounts of the
   Transfer, Deposit and Withdrawal rows. A lost, extra or wrongly decoded
   log breaks check 1 or 2.
3. cast decodes a sample of raw logs of every event type on its own
   (sig-event for topic0, abi-decode for the values); the result must match
   the rows of decoded.csv.

Checks 1 and 2 are the accounting rules of WETH9 and rely on its event names.
The fork from config.env must be running; scripts/run_pipeline.sh starts it.
The results are also saved to DATA_DIR/verify.json for the dashboard.
"""

import csv
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from decode import (
    ROOT, column_by_parameter, count_addresses, json_text, load_config, load_events, summary_parameters, write_text,
)

TOP_ADDRESSES = 10
SAMPLE_PER_EVENT = 5
RPC_ATTEMPTS = 3
PAD = " " * 9


class Cast:
    """Runs the cast binary of Foundry against one RPC endpoint."""

    def __init__(self, rpc_url):
        self.rpc_url = rpc_url
        self.binary = shutil.which("cast") or shutil.which("cast", path=str(Path.home() / ".foundry" / "bin"))
        if self.binary is None:
            raise RuntimeError("cast not found: install Foundry (https://getfoundry.sh)")

    def run(self, *arguments):
        """Returns the stdout lines of `cast <arguments>`; raises RuntimeError when cast fails."""
        try:
            result = subprocess.run([self.binary, *arguments], capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"cast {arguments[0]} did not answer in 120 seconds") from None
        output = result.stdout.decode("utf-8", errors="replace").strip()
        if result.returncode != 0 or not output:
            details = result.stderr.decode("utf-8", errors="replace").strip() or output
            details = details.encode("ascii", errors="replace").decode("ascii")
            raise RuntimeError(f"cast {arguments[0]} failed: {details}")
        return output.splitlines()

    def rpc(self, *arguments):
        """Like run, for commands that query the node. Public RPCs fail now and then, so it retries."""
        for attempt in range(1, RPC_ATTEMPTS + 1):
            try:
                return self.run(*arguments, "--rpc-url", self.rpc_url)
            except RuntimeError:
                if attempt == RPC_ATTEMPTS:
                    raise
                time.sleep(2)

    def chain_id(self):
        return self.rpc("chain-id")[0]

    def balance(self, address, block):
        """ETH balance of an address in wei at the end of a block."""
        return int(self.rpc("balance", address, "--block", str(block))[0])

    def balance_of(self, token, holder, block):
        """Token balance; cast prints `15000000000000000 [1.5e16]`, the first word is the number."""
        lines = self.rpc("call", token, "balanceOf(address)(uint256)", holder, "--block", str(block))
        return int(lines[0].split()[0])

    def code(self, address, block):
        return self.rpc("code", address, "--block", str(block))[0]


def address_kind(code):
    """EOA has no code; an EIP-7702 delegation is 0xef0100 plus an address; anything else is a contract."""
    if code == "0x":
        return "EOA"
    if code.startswith("0xef0100") and len(code) == 48:
        return "EOA+7702"
    return "contract"


def read_rows(path):
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        for column in ("block", "log_index", "amount_raw"):
            row[column] = int(row[column])
    return rows


def verdict(ok):
    return "OK" if ok else "MISMATCH"


def check_eth_balance(cast, config, rows):
    contract = config["CONTRACT"]
    before, after = int(config["FROM_BLOCK"]) - 1, int(config["TO_BLOCK"])
    balance_before, balance_after = cast.balance(contract, before), cast.balance(contract, after)
    deposited = sum(row["amount_raw"] for row in rows if row["event"] == "Deposit")
    withdrawn = sum(row["amount_raw"] for row in rows if row["event"] == "Withdrawal")
    ok = balance_after - balance_before == deposited - withdrawn
    print("[verify] 1/3 ETH held by the contract, wei")
    print(f"{PAD}balance at block {before}: {balance_before}")
    print(f"{PAD}balance at block {after}: {balance_after}")
    print(f"{PAD}change:               {balance_after - balance_before}")
    print(f"{PAD}Deposit - Withdrawal: {deposited - withdrawn}  {verdict(ok)}")
    return {
        "balance_before": str(balance_before),
        "balance_after": str(balance_after),
        "change": str(balance_after - balance_before),
        "deposit_minus_withdrawal": str(deposited - withdrawn),
        "ok": ok,
    }


def check_token_balances(cast, config, rows):
    contract = config["CONTRACT"]
    before, after = int(config["FROM_BLOCK"]) - 1, int(config["TO_BLOCK"])
    moving = [row for row in rows if row["event"] in ("Transfer", "Deposit", "Withdrawal")]
    top = count_addresses(rows)[:TOP_ADDRESSES]
    print(f"[verify] 2/3 balanceOf of the {len(top)} most active addresses, blocks {before} -> {after}, wei")
    results = []
    for address, logs in top:
        received = sum(row["amount_raw"] for row in moving if row["to"] == address)
        sent = sum(row["amount_raw"] for row in moving if row["from"] == address)
        balance_before = cast.balance_of(contract, address, before)
        balance_after = cast.balance_of(contract, address, after)
        ok = balance_after - balance_before == received - sent
        kind = address_kind(cast.code(address, after))
        print(f"{PAD}{address} {kind:<8} {logs:>4} logs: {balance_before} -> {balance_after}")
        print(f"{PAD}    change {balance_after - balance_before:+d}, from logs {received - sent:+d}  {verdict(ok)}")
        results.append({
            "address": address,
            "kind": kind,
            "logs": logs,
            "balance_before": str(balance_before),
            "balance_after": str(balance_after),
            "change": str(balance_after - balance_before),
            "change_from_logs": str(received - sent),
            "ok": ok,
        })
    return results


def event_declaration(event):
    """Transfer(address indexed src, address indexed dst, uint256 wad): the form cast commands take."""
    parameters = ", ".join(
        f"{parameter['type']}{' indexed' if parameter['indexed'] else ''} {parameter['name']}"
        for parameter in event["inputs"]
    )
    return f"{event['name']}({parameters})"


def sample_keys(rows):
    """(block, log_index) of a few rows spread from the first to the last one, plus the largest amount."""
    step = max(1, (len(rows) - 1) // (SAMPLE_PER_EVENT - 1))
    picked = rows[::step][:SAMPLE_PER_EVENT - 1] + [rows[-1], max(rows, key=lambda row: row["amount_raw"])]
    return sorted({(row["block"], row["log_index"]) for row in picked})


def check_against_cast(cast, events, raw_logs, rows):
    """Compares rows of decoded.csv with what cast makes of the same raw logs.

    All parameters are single 32-byte words, so topics[1:] glued to data is
    the plain ABI encoding of (indexed parameters..., other parameters...),
    which `cast abi-decode` can read.
    """
    print("[verify] 3/3 cast decodes a sample of raw logs to the same values as decoded.csv")
    raw_by_key = {(int(log["blockNumber"], 16), int(log["logIndex"], 16)): log for log in raw_logs}
    rows_by_key = {(row["block"], row["log_index"]): row for row in rows}
    same_keys = len(raw_logs) == len(rows) and raw_by_key.keys() == rows_by_key.keys()
    print(f"{PAD}raw_logs.json: {len(raw_logs)} logs, decoded.csv: {len(rows)} rows, same keys  {verdict(same_keys)}")
    result = {"raw_logs": len(raw_logs), "rows": len(rows), "same_keys": same_keys, "events": [], "ok": same_keys}
    if not same_keys:
        return result
    for topic0, event in events.items():
        event_rows = [row for row in rows if row["event"] == event["name"]]
        if not event_rows:
            print(f"{PAD}{event['name']}: no logs in the range")
            continue
        topic0_ok = cast.run("sig-event", event_declaration(event))[0] == topic0
        parameters = [parameter for parameter in event["inputs"] if parameter["indexed"]]
        parameters += [parameter for parameter in event["inputs"] if not parameter["indexed"]]
        signature = "f()(" + ",".join(parameter["type"] for parameter in parameters) + ")"
        keys = sample_keys(event_rows)
        matched = 0
        for key in keys:
            log, row = raw_by_key[key], rows_by_key[key]
            words = "".join(topic[2:] for topic in log["topics"][1:]) + log["data"][2:]
            values = [line.split()[0] for line in cast.run("abi-decode", signature, "0x" + words)]
            decoded = {"from": "", "to": ""}
            decoded.update({parameter["column"]: value for parameter, value in zip(parameters, values)})
            matched += (
                len(values) == len(parameters)
                and log["topics"][0] == topic0
                and all(str(row[column]) == decoded[column] for column in ("from", "to", "amount_raw"))
            )
        ok = topic0_ok and matched == len(keys)
        summary = f"topic0 {verdict(topic0_ok)}, {matched} of {len(keys)} sampled logs match"
        print(f"{PAD}{event['name']}: {summary}  {verdict(ok)}")
        result["events"].append(
            {"event": event["name"], "topic0_ok": topic0_ok, "sampled": len(keys), "matched": matched, "ok": ok}
        )
        result["ok"] = result["ok"] and ok
    return result


def main():
    config = load_config()
    data_dir = ROOT / config["DATA_DIR"]
    for name in ("raw_logs.json", "decoded.csv"):
        if not (data_dir / name).exists():
            raise RuntimeError(f"{data_dir / name} not found: run scripts/fetch_logs.sh and scripts/decode.py first")
    rows = read_rows(data_dir / "decoded.csv")
    with open(data_dir / "raw_logs.json", encoding="utf-8") as file:
        raw_logs = json.load(file)
    events = load_events(ROOT / config["ABI_FILE"], column_by_parameter(config))

    cast = Cast(f"http://127.0.0.1:{config['ANVIL_PORT']}")
    try:
        chain_id = cast.chain_id()
    except RuntimeError as error:
        raise RuntimeError(f"no node at {cast.rpc_url}, start the Anvil fork first ({error})") from None
    if chain_id != config["CHAIN_ID"]:
        raise RuntimeError(f"node at {cast.rpc_url} has chain id {chain_id}, expected {config['CHAIN_ID']}")

    eth_balance = check_eth_balance(cast, config, rows)
    token_balances = check_token_balances(cast, config, rows)
    cast_check = check_against_cast(cast, events, raw_logs, rows)
    ok = eth_balance["ok"] and all(item["ok"] for item in token_balances) and cast_check["ok"]
    result = {
        "parameters": summary_parameters(config),
        "decoded_csv_sha256": hashlib.sha256((data_dir / "decoded.csv").read_bytes()).hexdigest(),
        "block_before": int(config["FROM_BLOCK"]) - 1,
        "block_after": int(config["TO_BLOCK"]),
        "eth_balance": eth_balance,
        "token_balances": token_balances,
        "cast_check": cast_check,
        "ok": ok,
    }
    write_text(data_dir / "verify.json", json_text(result))
    if not ok:
        sys.exit("[verify] FAILED: decoded.csv does not agree with the chain")
    print(f"[verify] all checks passed, saved {config['DATA_DIR']}/verify.json")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError) as error:
        sys.exit(f"ERROR: {error}")
