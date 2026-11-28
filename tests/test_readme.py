"""README.md must quote the figures of the data folder, not figures of some earlier run.

    python -m unittest discover -s tests
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decode


class ReadmeFiguresTest(unittest.TestCase):
    def setUp(self):
        config = decode.load_config(environ={})
        data_dir = ROOT / config["DATA_DIR"]
        if not ((data_dir / "summary.json").exists() and (data_dir / "verify.json").exists()):
            self.skipTest("the data folder is not complete")
        self.summary = json.loads((data_dir / "summary.json").read_text(encoding="utf-8"))
        self.verification = json.loads((data_dir / "verify.json").read_text(encoding="utf-8"))
        if self.summary["parameters"] != decode.summary_parameters(config):
            self.skipTest("the data folder was produced with other parameters than config.env")
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        # "3 588" and "62,8 %" in the prose are 3588 and 62.8 in the data
        text = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}(?!\d))", "", text)
        self.readme = re.sub(r"(?<=\d),(?=\d)", ".", text)

    def assert_quoted(self, value, what):
        self.assertIn(str(value), self.readme, f"README.md does not mention {what}: {value}")

    def test_totals(self):
        totals = self.summary["totals"]
        for key in ("logs", "transactions", "blocks_with_logs", "unique_addresses", "addresses_with_one_log",
                    "logs_with_top5_addresses", "logs_with_top5_addresses_percent"):
            self.assert_quoted(totals[key], key)

    def test_events(self):
        for item in self.summary["events"]:
            self.assert_quoted(item["logs"], f"the number of {item['event']} logs")
            self.assert_quoted(item["share_percent"], f"the share of {item['event']} logs")
            self.assert_quoted(item["amount_median"], f"the median amount of {item['event']}")
            if not item["max_uint256_amounts"]:
                self.assert_quoted(item["amount_sum"], f"the sum of {item['event']} amounts")
                self.assert_quoted(item["amount_max"], f"the largest {item['event']} amount")

    def test_top_five_addresses(self):
        for item in self.summary["top_addresses"][:5]:
            self.assert_quoted(item["address"], "an address of the top five")
            self.assert_quoted(item["logs"], f"the number of logs of {item['address']}")
            self.assert_quoted(item["share_percent"], f"the share of {item['address']}")

    def test_verification(self):
        balance = self.verification["eth_balance"]
        for key in ("balance_before", "balance_after", "change", "deposit_minus_withdrawal"):
            self.assert_quoted(balance[key], key)
        for item in self.verification["token_balances"]:
            self.assert_quoted(item["address"], "a verified address")
            self.assert_quoted(item["balance_after"], f"the balance of {item['address']}")


if __name__ == "__main__":
    unittest.main()
