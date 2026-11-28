"""Offline tests of the helpers of verify.py; the checks themselves need the fork.

    python -m unittest discover -s tests
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decode
import verify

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


if __name__ == "__main__":
    unittest.main()
