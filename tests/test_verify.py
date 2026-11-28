"""Offline tests of the helpers of verify.py; the checks themselves need the fork.

    python -m unittest discover -s tests
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decode
import verify
from test_decode import APPROVAL, CONFIG, DEPOSIT, TRANSFER, WITHDRAWAL, changed

COLUMNS = {"src": "from", "dst": "to", "guy": "to", "wad": "amount_raw"}
EVENTS = {event["name"]: event for event in decode.load_events(ROOT / "abi" / "weth9.events.json", COLUMNS).values()}


def rows(count):
    return [{"block": 100 + index, "log_index": 0, "amount_raw": (index * 7) % 11} for index in range(count)]


class AddressKindTest(unittest.TestCase):
    def test_empty_code_is_an_ordinary_address(self):
        self.assertEqual(verify.address_kind("0x"), "EOA")

    def test_delegation_designator_of_eip_7702(self):
        self.assertEqual(verify.address_kind("0xef0100" + "63c0c19a282a1b52b07dd5a65b58948a07dae32b"), "EOA+7702")

    def test_anything_else_is_a_contract(self):
        self.assertEqual(verify.address_kind("0x6080604052"), "contract")
        self.assertEqual(verify.address_kind("0xef0100" + "63c0"), "contract")
        self.assertEqual(verify.address_kind("0x" + "60" * 23), "contract")


class SampleTest(unittest.TestCase):
    def test_small_sets_are_taken_whole(self):
        for count in (1, 2, 5):
            self.assertEqual(len(verify.sample_keys(rows(count))), count)

    def test_first_last_and_largest_rows_are_in_the_sample(self):
        data = rows(100)
        keys = verify.sample_keys(data)
        largest = max(data, key=lambda row: row["amount_raw"])
        self.assertIn((100, 0), keys)
        self.assertIn((199, 0), keys)
        self.assertIn((largest["block"], 0), keys)
        self.assertLessEqual(len(keys), verify.SAMPLE_PER_EVENT + 1)
        self.assertEqual(keys, sorted(keys))


class DeclarationTest(unittest.TestCase):
    def test_declarations_in_the_form_cast_takes(self):
        self.assertEqual(
            verify.event_declaration(EVENTS["Transfer"]),
            "Transfer(address indexed src, address indexed dst, uint256 wad)",
        )
        self.assertEqual(verify.event_declaration(EVENTS["Deposit"]), "Deposit(address indexed dst, uint256 wad)")


class FakeCast:
    """Stands in for cast and the fork: a chain whose balances changed exactly as the given rows say."""

    def __init__(self, rows):
        self.before, self.after = int(CONFIG["FROM_BLOCK"]) - 1, int(CONFIG["TO_BLOCK"])
        self.change = {}
        for row in rows:
            if row["event"] != "Approval":
                self.change[row["to"]] = self.change.get(row["to"], 0) + row["amount_raw"]
                self.change[row["from"]] = self.change.get(row["from"], 0) - row["amount_raw"]
        deposits = sum(row["amount_raw"] for row in rows if row["event"] == "Deposit")
        self.eth_change = deposits - sum(row["amount_raw"] for row in rows if row["event"] == "Withdrawal")

    def balance(self, address, block):
        return 10**18 + (self.eth_change if block == self.after else 0)

    def balance_of(self, token, holder, block):
        return 10**18 + (self.change.get(holder, 0) if block == self.after else 0)

    def code(self, address, block):
        return "0x"

    def run(self, command, signature, *arguments):
        if command == "sig-event":
            return [topic0 for topic0, event in LOADED.items() if verify.event_declaration(event) == signature]
        types = signature[len("f()("):-1].split(",")
        words = [arguments[0][2:][64 * index:64 * index + 64] for index in range(len(types))]
        return [str(decode.decode_word(abi_type, word)) for abi_type, word in zip(types, words)]


LOADED = decode.load_events(ROOT / "abi" / "weth9.events.json", COLUMNS)
RAW_LOGS = [TRANSFER, changed(TRANSFER, logIndex="0x7a"), DEPOSIT, APPROVAL, WITHDRAWAL]


def quiet(check, *arguments):
    with contextlib.redirect_stdout(io.StringIO()):
        return check(*arguments)


class ChecksTest(unittest.TestCase):
    """The checks must pass on a table that agrees with the chain and fail on one that does not."""

    def setUp(self):
        self.rows = decode.decode_logs(RAW_LOGS, LOADED, CONFIG)
        self.cast = FakeCast(self.rows)

    def test_all_checks_pass_on_a_correct_table(self):
        self.assertTrue(quiet(verify.check_eth_balance, self.cast, CONFIG, self.rows)["ok"])
        self.assertTrue(all(item["ok"] for item in quiet(verify.check_token_balances, self.cast, CONFIG, self.rows)))
        self.assertTrue(quiet(verify.check_against_cast, self.cast, LOADED, RAW_LOGS, self.rows)["ok"])

    def test_a_lost_deposit_breaks_the_eth_invariant(self):
        rows = [row for row in self.rows if row["event"] != "Deposit"]
        result = quiet(verify.check_eth_balance, self.cast, CONFIG, rows)
        self.assertFalse(result["ok"])
        self.assertNotEqual(result["change"], result["deposit_minus_withdrawal"])

    def test_a_lost_transfer_breaks_the_balances_of_both_sides(self):
        rows = self.rows[1:]
        results = quiet(verify.check_token_balances, self.cast, CONFIG, rows)
        failed = [item["address"] for item in results if not item["ok"]]
        self.assertEqual(sorted(failed), sorted([self.rows[0]["from"], self.rows[0]["to"]]))

    def test_a_wrong_amount_is_caught_by_the_comparison_with_cast(self):
        rows = [dict(row, amount_raw=row["amount_raw"] + 1) if row["event"] == "Transfer" else row for row in self.rows]
        result = quiet(verify.check_against_cast, self.cast, LOADED, RAW_LOGS, rows)
        self.assertFalse(result["ok"])
        self.assertEqual([item["event"] for item in result["events"] if not item["ok"]], ["Transfer"])

    def test_a_missing_row_is_caught_before_the_sample_is_taken(self):
        result = quiet(verify.check_against_cast, self.cast, LOADED, RAW_LOGS, self.rows[2:])
        self.assertFalse(result["same_keys"])
        self.assertFalse(result["ok"])


if __name__ == "__main__":
    unittest.main()
