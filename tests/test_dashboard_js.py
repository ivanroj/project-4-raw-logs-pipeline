"""The dashboard decodes logs in the browser, in JavaScript. This test makes sure that code agrees with Python.

It needs Node.js and is skipped without it (GitHub Actions has it, so in CI the check always runs):

    python -m unittest discover -s tests
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decode
from keccak import keccak256
from test_decode import APPROVAL, DEPOSIT, TRANSFER, WITHDRAWAL, changed

WORD = "0x" + "ab" * 32
# (why Python refuses the log, the log)
BROKEN = [
    ("one topic is missing", changed(TRANSFER, topics=TRANSFER["topics"][:2])),
    ("one topic too many", changed(DEPOSIT, topics=DEPOSIT["topics"] + [WORD])),
    ("no topics at all", changed(TRANSFER, topics=[])),
    ("topics is not a list", changed(TRANSFER, topics=TRANSFER["topics"][0])),
    ("the event is not in the ABI", changed(TRANSFER, topics=[WORD] + TRANSFER["topics"][1:])),
    ("an address with non-zero upper bytes", changed(APPROVAL, topics=APPROVAL["topics"][:2] + [WORD])),
    ("a topic shorter than 32 bytes", changed(TRANSFER, topics=TRANSFER["topics"][:2] + ["0x01"])),
    ("a topic without the 0x prefix", changed(TRANSFER, topics=[TRANSFER["topics"][0][2:]] + TRANSFER["topics"][1:])),
    ("data cut by one byte", changed(WITHDRAWAL, data=WITHDRAWAL["data"][:-2])),
    ("empty data where a value is expected", changed(DEPOSIT, data="0x")),
    ("data with one word too many", changed(TRANSFER, data=TRANSFER["data"] + "00" * 32)),
    ("data that is not hex", changed(TRANSFER, data="0x" + "zz" * 32)),
    ("data that is not a string", changed(TRANSFER, data=None)),
]


class DashboardCoreTest(unittest.TestCase):
    def test_javascript_decoder_agrees_with_python(self):
        node = shutil.which("node")
        if node is None:
            if os.environ.get("CI"):
                self.fail("Node.js not found: in CI this check must run")
            self.skipTest("Node.js is not installed")
        config = decode.load_config(environ={})
        data_dir = ROOT / config["DATA_DIR"]
        if not ((data_dir / "raw_logs.json").exists() and (data_dir / "decoded.csv").exists()):
            self.skipTest("the data folder is not complete")
        events = decode.load_events(ROOT / config["ABI_FILE"], decode.column_by_parameter(config))
        for why, log in BROKEN:
            with self.assertRaises(decode.DecodeError, msg=why):
                decode.decode_log(log, events)

        rows = decode.read_rows(data_dir / "decoded.csv")
        decimals = int(config["TOKEN_DECIMALS"])
        amounts = [0, 1, 10**decimals, 15 * 10**(decimals - 1), 2**256 - 1, -13800000000000000]
        # 135, 136 and 137 bytes: one byte less than a block of the sponge, exactly a block, one byte more
        messages = [b"", b"abc"] + [bytes(range(length)) for length in (135, 136, 137)]
        cases = {
            "keccak": [[data.hex(), keccak256(data).hex()] for data in messages],
            "addresses": sorted({row[column] for row in rows for column in ("from", "to")} - {""})[:50],
            "amounts": [
                [str(raw), places, decode.format_amount(raw, places)] for raw in amounts for places in (decimals, 0, 6)
            ],
            "events": list(events.values()),
            "decimals": decimals,
            "broken": BROKEN,
        }
        with tempfile.TemporaryDirectory() as folder:
            cases_file = Path(folder) / "cases.json"
            cases_file.write_text(json.dumps(cases), encoding="utf-8")
            command = [node, str(ROOT / "tests" / "core_check.js"), str(cases_file),
                       str(data_dir / "raw_logs.json"), str(data_dir / "decoded.csv")]
            result = subprocess.run(command, capture_output=True, timeout=300)
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, output)


if __name__ == "__main__":
    unittest.main()
