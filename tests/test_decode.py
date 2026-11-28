"""Offline tests of the decoder. Run from the project root:

    python -m unittest discover -s tests
"""

import csv
import hashlib
import json
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import decode
from keccak import _sponge, keccak256

CONFIG = {
    "CHAIN_ID": "11155111",
    "CONTRACT": "0xfFf9976782d46CC05630D1f6eBAb18b2324d6B14",
    "FROM_BLOCK": "12220000",
    "TO_BLOCK": "12224999",
    "ABI_FILE": "abi/weth9.events.json",
    "TOKEN_DECIMALS": "18",
    "FROM_PARAMS": "src",
    "TO_PARAMS": "dst,guy",
    "AMOUNT_PARAMS": "wad",
}
EVENTS = decode.load_events(ROOT / CONFIG["ABI_FILE"], decode.column_by_parameter(CONFIG))

TOPIC0 = {
    "Transfer": "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef",
    "Approval": "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925",
    "Deposit": "0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c",
    "Withdrawal": "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65",
}
MAX_UINT256_DATA = "0x" + "f" * 64


def raw_log(topics, data, block, timestamp, tx_hash, log_index):
    """A log with the fields the decoder reads, shaped as `cast logs --json` prints it."""
    return {
        "address": "0xfff9976782d46cc05630d1f6ebab18b2324d6b14",
        "topics": topics,
        "data": data,
        "blockNumber": block,
        "blockTimestamp": timestamp,
        "transactionHash": tx_hash,
        "logIndex": log_index,
        "removed": False,
    }


# The first log of every event type in blocks 12220000..12224999, copied from data/raw_logs.json.
TRANSFER = raw_log(
    [
        TOPIC0["Transfer"],
        "0x000000000000000000000000c9970147ebf1c6e2cb3369bbf413f740ce474457",
        "0x00000000000000000000000024a8bd32ee1bcfc6302407bf46c5df15dbd9a412",
    ],
    "0x000000000000000000000000000000000000000000000000000e35fa931a0000",
    "0xba766f",
    "0x6b08d1cc",
    "0x09d536bcfa8b718ec9921e2acad75960751864cd3c6ad0006b5b8c97bf791055",
    "0x79",
)
DEPOSIT = raw_log(
    [TOPIC0["Deposit"], "0x000000000000000000000000478158e4b8547035e4b11ff80d4950c8f30702b8"],
    "0x0000000000000000000000000000000000000000000000000016345785d8a000",
    "0xba7697",
    "0x6b08d3ac",
    "0xd927833a03d2792499318b72099fe41094834f3e514092a534ab9f98d5ae4858",
    "0x27",
)
APPROVAL = raw_log(
    [
        TOPIC0["Approval"],
        "0x0000000000000000000000007e3d929ebd5bdc84d02bd3205c777578f33a214d",
        "0x000000000000000000000000ecfcf3b4ec647c4ca6d49108b311b7a7c9543fea",
    ],
    "0x0000000000000000000000000000000000000000000000000000000000000000",
    "0xba76bd",
    "0x6b08d574",
    "0xf26ffc0767e3895280dd0a917f6700d20fe07b35bf604a5ceefcc9feee3c7387",
    "0xd2",
)
WITHDRAWAL = raw_log(
    [TOPIC0["Withdrawal"], "0x0000000000000000000000003bfa4769fb09eefc5a80d6e87c3b9c650f7ae48e"],
    "0x000000000000000000000000000000000000000000000000004763742ba068c6",
    "0xba770d",
    "0x6b08d958",
    "0xb8bee9cff3b654d2444876eb829ac1bdc12ef12773e81b3fa92b51dab7248742",
    "0x1a0",
)

# event, block, log_index, timestamp_utc, from, to, amount_raw, amount
EXPECTED_ROWS = [
    ("Transfer", 12220015, 121, "2026-11-27T00:41:48Z", "0xC9970147ebF1C6e2cB3369BBf413F740ce474457",
     "0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412", 4000000000000000, "0.004"),
    ("Deposit", 12220055, 39, "2026-11-27T00:49:48Z", "",
     "0x478158E4b8547035e4B11FF80d4950c8F30702B8", 6250000000000000, "0.00625"),
    ("Approval", 12220093, 210, "2026-11-27T00:57:24Z", "0x7e3d929EbD5bDC84d02Bd3205c777578f33A214D",
     "0xeCFCf3b4eC647c4Ca6D49108b311b7a7C9543fea", 0, "0"),
    ("Withdrawal", 12220173, 416, "2026-11-27T01:14:00Z", "0x3bFA4769FB09eefC5a80d6E87c3B9C650f7Ae48E",
     "", 20094073945745606, "0.020094073945745606"),
]


def changed(log, **fields):
    """A copy of the log with some fields replaced."""
    return {**log, **fields}


def event_abi(name, inputs):
    return [{"type": "event", "name": name, "anonymous": False, "inputs": inputs}]


def load_abi(abi, config=CONFIG):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "abi.json"
        path.write_text(json.dumps(abi), encoding="utf-8")
        return decode.load_events(path, decode.column_by_parameter(config))


class KeccakTest(unittest.TestCase):
    def test_known_digests(self):
        self.assertEqual(keccak256(b"").hex(), "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470")
        self.assertEqual(keccak256(b"abc").hex(), "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45")

    def test_padding_around_block_size(self):
        """135, 136 and 137 bytes are the edge cases of the 136-byte block. Digests are from `cast keccak`."""
        expected = {
            135: "cbdfd9dee5faad3818d6b06f95a219fd290b0e1706f6a82e5a595b9ce9faca62",
            136: "7ce759f1ab7f9ce437719970c26b0a66ff11fe3e38e17df89cf5d29c7d7f807e",
            137: "ac73d4fae68b8453f764007c1a20ce95994187861f0c3227a3a8e99a73a3b1db",
        }
        for length, digest in expected.items():
            self.assertEqual(keccak256(bytes(range(length))).hex(), digest)

    def test_permutation_against_hashlib(self):
        """SHA3-256 differs from Keccak-256 only in the padding byte, so hashlib can check all the rest."""
        generator = random.Random(4)
        for length in range(300):
            data = bytes(generator.getrandbits(8) for _ in range(length))
            self.assertEqual(_sponge(data, 0x06), hashlib.sha3_256(data).digest())

    def test_is_not_sha3(self):
        self.assertNotEqual(keccak256(b""), hashlib.sha3_256(b"").digest())


class AbiTest(unittest.TestCase):
    def test_topic0_of_weth9_events(self):
        self.assertEqual({event["name"]: topic0 for topic0, event in EVENTS.items()}, TOPIC0)

    def test_signature_keeps_types_only(self):
        self.assertEqual(EVENTS[TOPIC0["Transfer"]]["signature"], "Transfer(address,address,uint256)")

    def test_uint_means_uint256(self):
        abi = event_abi("Deposit", [
            {"name": "dst", "type": "address", "indexed": True},
            {"name": "wad", "type": "uint", "indexed": False},
        ])
        self.assertEqual(list(load_abi(abi)), [TOPIC0["Deposit"]])

    def test_parameter_names_are_taken_from_config(self):
        """The same log decodes to the same row with an ABI that uses the OpenZeppelin names."""
        abi = event_abi("Transfer", [
            {"name": "from", "type": "address", "indexed": True},
            {"name": "to", "type": "address", "indexed": True},
            {"name": "value", "type": "uint256", "indexed": False},
        ])
        config = dict(CONFIG, FROM_PARAMS="from,owner", TO_PARAMS="to,spender", AMOUNT_PARAMS="value")
        row = decode.decode_logs([TRANSFER], load_abi(abi, config), config)[0]
        self.assertEqual((row["from"], row["to"], row["amount_raw"]), EXPECTED_ROWS[0][4:7])

    def test_parameter_without_csv_column_is_rejected(self):
        abi = event_abi("Deposit", [
            {"name": "who", "type": "address", "indexed": True},
            {"name": "wad", "type": "uint256", "indexed": False},
        ])
        with self.assertRaisesRegex(ValueError, "not mapped"):
            load_abi(abi)

    def test_dynamic_type_is_rejected(self):
        abi = event_abi("Deposit", [
            {"name": "dst", "type": "address", "indexed": True},
            {"name": "wad", "type": "string", "indexed": False},
        ])
        with self.assertRaisesRegex(ValueError, "cannot fill"):
            load_abi(abi)

    def test_anonymous_event_is_rejected(self):
        abi = event_abi("Deposit", [])
        abi[0]["anonymous"] = True
        with self.assertRaisesRegex(ValueError, "anonymous"):
            load_abi(abi)


class AddressTest(unittest.TestCase):
    def test_eip55_vectors(self):
        for address in (
            "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
            "0x52908400098527886E0F7030069857D2E4169EE7",
            "0xde709f2102306220921060314715629080e2fb77",
        ):
            self.assertEqual(decode.to_checksum_address(address.lower()), address)
            self.assertEqual(decode.to_checksum_address(address.upper().replace("0X", "0x")), address)

    def test_wrong_length_is_rejected(self):
        with self.assertRaises(decode.DecodeError):
            decode.to_checksum_address("0x1234")


class ReferenceLogsTest(unittest.TestCase):
    def test_first_log_of_every_event(self):
        rows = decode.decode_logs([TRANSFER, DEPOSIT, APPROVAL, WITHDRAWAL], EVENTS, CONFIG)
        keys = ("event", "block", "log_index", "timestamp_utc", "from", "to", "amount_raw", "amount")
        self.assertEqual([tuple(row[key] for key in keys) for row in rows], EXPECTED_ROWS)

    def test_rows_are_sorted_by_block_and_log_index(self):
        rows = decode.decode_logs([WITHDRAWAL, APPROVAL, TRANSFER, DEPOSIT], EVENTS, CONFIG)
        self.assertEqual([row["block"] for row in rows], [12220015, 12220055, 12220093, 12220173])

    def test_timestamp_is_optional(self):
        log = dict(TRANSFER)
        del log["blockTimestamp"]
        self.assertEqual(decode.decode_logs([log], EVENTS, CONFIG)[0]["timestamp_utc"], "")

    def test_csv_text(self):
        lines = decode.csv_text(decode.decode_logs([TRANSFER, DEPOSIT], EVENTS, CONFIG)).split("\n")
        self.assertEqual(lines[0], "block,timestamp_utc,tx_hash,log_index,event,from,to,amount_raw,amount")
        self.assertEqual(
            lines[2],
            "12220055,2026-11-27T00:49:48Z,0xd927833a03d2792499318b72099fe41094834f3e514092a534ab9f98d5ae4858,"
            "39,Deposit,,0x478158E4b8547035e4B11FF80d4950c8F30702B8,6250000000000000,0.00625",
        )
        self.assertEqual(lines[3:], [""])


class StrictShapeTest(unittest.TestCase):
    """A log that does not fit the ABI is an error, never a silently skipped row."""

    def assert_rejected(self, log, message_part):
        with self.assertRaises(decode.DecodeError) as caught:
            decode.decode_logs([log], EVENTS, CONFIG)
        self.assertIn(message_part, str(caught.exception))

    def test_missing_topic(self):
        self.assert_rejected(changed(TRANSFER, topics=TRANSFER["topics"][:2]), "the log has 1 topics")

    def test_extra_topic(self):
        topics = DEPOSIT["topics"] + TRANSFER["topics"][1:2]
        self.assert_rejected(changed(DEPOSIT, topics=topics), "the log has 2 topics")

    def test_wrong_data_length(self):
        self.assert_rejected(changed(TRANSFER, data="0x"), "data must be 32 bytes long, got 0")
        self.assert_rejected(changed(TRANSFER, data=TRANSFER["data"] + "00" * 32), "data must be 32 bytes long, got 64")
        self.assert_rejected(changed(TRANSFER, data=TRANSFER["data"][:-2]), "whole number of 32-byte words")

    def test_data_is_not_hex(self):
        self.assert_rejected(changed(TRANSFER, data="0x" + "zz" * 32), "whole number of 32-byte words")
        self.assert_rejected(changed(TRANSFER, data=TRANSFER["data"][2:]), "not 0x-prefixed")

    def test_address_topic_with_dirty_upper_bytes(self):
        dirty = "0x01" + TRANSFER["topics"][1][4:]
        topics = [TRANSFER["topics"][0], dirty, TRANSFER["topics"][2]]
        self.assert_rejected(changed(TRANSFER, topics=topics), "non-zero upper 12 bytes")

    def test_short_topic(self):
        topics = [TRANSFER["topics"][0], "0x" + TRANSFER["topics"][1][-40:], TRANSFER["topics"][2]]
        self.assert_rejected(changed(TRANSFER, topics=topics), "32-byte words")

    def test_unknown_topic0(self):
        unknown = "0x" + "ab" * 32
        self.assert_rejected(changed(TRANSFER, topics=[unknown] + TRANSFER["topics"][1:]), unknown + " x1")

    def test_no_topics(self):
        self.assert_rejected(changed(TRANSFER, topics=[]), "no topics")

    def test_log_of_another_contract(self):
        other = "0x7b79995e5f793a07bc00c21412e50ecae098e7f9"
        self.assert_rejected(changed(TRANSFER, address=other), "not by CONTRACT")

    def test_block_outside_the_range(self):
        self.assert_rejected(changed(TRANSFER, blockNumber=hex(12219999)), "outside 12220000..12224999")
        self.assert_rejected(changed(TRANSFER, blockNumber=hex(12225000)), "outside 12220000..12224999")

    def test_duplicate_log(self):
        with self.assertRaisesRegex(decode.DecodeError, "second log with block 12220015 and logIndex 121"):
            decode.decode_logs([TRANSFER, dict(TRANSFER)], EVENTS, CONFIG)

    def test_missing_field(self):
        log = dict(TRANSFER)
        del log["data"]
        self.assert_rejected(log, "field 'data' is missing")

    def test_value_wider_than_its_type(self):
        abi = event_abi("Deposit", [
            {"name": "dst", "type": "address", "indexed": True},
            {"name": "wad", "type": "uint8", "indexed": False},
        ])
        events = load_abi(abi)
        topic0 = next(iter(events))
        small = changed(DEPOSIT, topics=[topic0, DEPOSIT["topics"][1]], data="0x" + "0" * 62 + "ff")
        self.assertEqual(decode.decode_logs([small], events, CONFIG)[0]["amount_raw"], 255)
        with self.assertRaisesRegex(decode.DecodeError, "does not fit into uint8"):
            decode.decode_logs([changed(small, data="0x" + "0" * 61 + "100")], events, CONFIG)

    def test_block_number_and_log_index_must_be_hex(self):
        self.assert_rejected(changed(TRANSFER, blockNumber="12220015"), "blockNumber is not a hex number")
        self.assert_rejected(changed(TRANSFER, logIndex="0xzz"), "logIndex is not a hex number")
        self.assert_rejected(changed(TRANSFER, blockTimestamp="0x"), "blockTimestamp is not a hex number")

    def test_removed_log(self):
        self.assert_rejected(changed(TRANSFER, removed=True), "removed")

    def test_error_names_the_position_of_the_log(self):
        with self.assertRaisesRegex(decode.DecodeError, "log #1: "):
            decode.decode_logs([TRANSFER, changed(DEPOSIT, data="0x")], EVENTS, CONFIG)

    def test_empty_array(self):
        with self.assertRaises(decode.DecodeError):
            decode.decode_logs([], EVENTS, CONFIG)


class BigNumberTest(unittest.TestCase):
    MAX_TEXT = "115792089237316195423570985008687907853269984665640564039457584007913129639935"

    def test_max_uint256_is_kept_exactly(self):
        row = decode.decode_logs([changed(APPROVAL, data=MAX_UINT256_DATA)], EVENTS, CONFIG)[0]
        self.assertEqual(row["amount_raw"], 2**256 - 1)
        self.assertEqual(row["amount"], self.MAX_TEXT[:-18] + "." + self.MAX_TEXT[-18:])
        self.assertIn("," + self.MAX_TEXT + ",", decode.csv_text([row]))

    def test_sum_above_uint256_is_exact(self):
        logs = [changed(APPROVAL, data=MAX_UINT256_DATA, logIndex=hex(index)) for index in range(3)]
        summary = decode.build_summary(decode.decode_logs(logs, EVENTS, CONFIG), CONFIG)
        self.assertEqual(summary["events"][0]["amount_raw_sum"], str(3 * (2**256 - 1)))
        self.assertEqual(summary["events"][0]["max_uint256_amounts"], 3)
        self.assertIn('"' + str(3 * (2**256 - 1)) + '"', decode.json_text(summary))

    def test_format_amount(self):
        cases = [
            (0, 18, "0"),
            (1, 18, "0.000000000000000001"),
            (10**18, 18, "1"),
            (15 * 10**17, 18, "1.5"),
            (10**20, 18, "100"),
            (1234567, 6, "1.234567"),
            (100, 0, "100"),
            # a balance that went down: the sign stays, the digits are those of the absolute value
            (-13800000000000000, 18, "-0.0138"),
            (-1, 18, "-0.000000000000000001"),
            (-(10**18), 18, "-1"),
            (-100, 0, "-100"),
        ]
        for raw, decimals, text in cases:
            self.assertEqual(decode.format_amount(raw, decimals), text)


class SummaryTest(unittest.TestCase):
    def test_totals_of_reference_logs(self):
        rows = decode.decode_logs([TRANSFER, DEPOSIT, APPROVAL, WITHDRAWAL], EVENTS, CONFIG)
        summary = decode.build_summary(rows, CONFIG)
        self.assertEqual(summary["totals"]["logs"], 4)
        self.assertEqual(summary["totals"]["transactions"], 4)
        self.assertEqual(summary["totals"]["blocks_with_logs"], 4)
        self.assertEqual(summary["totals"]["unique_addresses"], 6)
        self.assertEqual(summary["first_log"]["block"], 12220015)
        self.assertEqual(summary["last_log"]["log_index"], 416)
        names = [item["event"] for item in summary["events"]]
        self.assertEqual(names, ["Approval", "Deposit", "Transfer", "Withdrawal"])

    def test_address_in_both_places_counts_once(self):
        sender = TRANSFER["topics"][1]
        rows = decode.decode_logs([changed(TRANSFER, topics=[TOPIC0["Transfer"], sender, sender])], EVENTS, CONFIG)
        self.assertEqual(decode.count_addresses(rows), [("0xC9970147ebF1C6e2cB3369BBf413F740ce474457", 1)])

    def test_ties_go_by_lowercase_address(self):
        rows = decode.decode_logs([TRANSFER], EVENTS, CONFIG)
        self.assertEqual(
            decode.count_addresses(rows),
            [("0x24a8bD32ee1bCfc6302407Bf46c5DF15DbD9a412", 1), ("0xC9970147ebF1C6e2cB3369BBf413F740ce474457", 1)],
        )


class SqliteTest(unittest.TestCase):
    def test_table_mirrors_the_rows(self):
        logs = [TRANSFER, DEPOSIT, changed(APPROVAL, data=MAX_UINT256_DATA), WITHDRAWAL]
        rows = decode.decode_logs(logs, EVENTS, CONFIG)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "logs.sqlite"
            decode.write_sqlite(rows, path)
            decode.write_sqlite(rows, path)
            connection = sqlite3.connect(str(path))
            query = "SELECT event, from_address, to_address, amount_raw FROM logs ORDER BY block, log_index"
            stored = connection.execute(query).fetchall()
            connection.close()
        expected = [(row[0], row[4] or None, row[5] or None, str(row[6])) for row in EXPECTED_ROWS]
        expected[2] = expected[2][:3] + (str(2**256 - 1),)
        self.assertEqual(stored, expected)


class ConfigTest(unittest.TestCase):
    def test_environment_overrides_the_file(self):
        config = decode.load_config(environ={"FROM_BLOCK": "1", "UNRELATED": "x"})
        self.assertEqual(config["FROM_BLOCK"], "1")
        self.assertNotIn("UNRELATED", config)
        self.assertLessEqual(set(decode.CONFIG_KEYS), set(config))

    def test_bad_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "TO_BLOCK must be a whole number"):
            decode.load_config(environ={"TO_BLOCK": "latest"})
        with self.assertRaisesRegex(ValueError, "not an address"):
            decode.load_config(environ={"CONTRACT": "0x123"})


class CommittedDataTest(unittest.TestCase):
    """decoded.csv and summary.json in the data folder are what the code makes of raw_logs.json."""

    def test_outputs_match_raw_logs(self):
        config = decode.load_config(environ={})
        data_dir = ROOT / config["DATA_DIR"]
        names = ("raw_logs.json", "decoded.csv", "summary.json")
        raw_path, csv_path, summary_path = (data_dir / name for name in names)
        if not (raw_path.exists() and csv_path.exists() and summary_path.exists()):
            self.skipTest("the data folder is not complete")
        summary_bytes = summary_path.read_bytes()
        if json.loads(summary_bytes.decode("utf-8"))["parameters"] != decode.summary_parameters(config):
            self.skipTest("the data folder was produced with other parameters than config.env")
        events = decode.load_events(ROOT / config["ABI_FILE"], decode.column_by_parameter(config))
        rows = decode.decode_logs(json.loads(raw_path.read_text(encoding="utf-8")), events, config)
        self.assertTrue(decode.csv_text(rows).encode("utf-8") == csv_path.read_bytes(), "decoded.csv is stale")
        summary = decode.build_summary(rows, config)
        self.assertTrue(decode.json_text(summary).encode("utf-8") == summary_bytes, "summary.json is stale")

    def test_rows_encode_back_to_the_raw_logs(self):
        """Decoding loses nothing: every CSV row rebuilds the topics and data of its raw log."""
        config = decode.load_config(environ={})
        data_dir = ROOT / config["DATA_DIR"]
        if not ((data_dir / "raw_logs.json").exists() and (data_dir / "decoded.csv").exists()):
            self.skipTest("the data folder is not complete")
        events = decode.load_events(ROOT / config["ABI_FILE"], decode.column_by_parameter(config))
        by_name = {event["name"]: event for event in events.values()}
        raw_logs = json.loads((data_dir / "raw_logs.json").read_text(encoding="utf-8"))
        with open(data_dir / "decoded.csv", encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), len(raw_logs))
        for row, log in zip(rows, raw_logs):
            event = by_name[row["event"]]
            topics, data = [event["topic0"]], "0x"
            for parameter in event["inputs"]:
                if parameter["column"] == "amount_raw":
                    word = format(int(row["amount_raw"]), "064x")
                else:
                    word = "0" * 24 + row[parameter["column"]][2:].lower()
                if parameter["indexed"]:
                    topics.append("0x" + word)
                else:
                    data += word
            self.assertEqual((topics, data), (log["topics"], log["data"]))

    def test_verify_json_belongs_to_this_table(self):
        config = decode.load_config(environ={})
        data_dir = ROOT / config["DATA_DIR"]
        if not ((data_dir / "verify.json").exists() and (data_dir / "decoded.csv").exists()):
            self.skipTest("the data folder is not complete")
        verification = json.loads((data_dir / "verify.json").read_text(encoding="utf-8"))
        digest = hashlib.sha256((data_dir / "decoded.csv").read_bytes()).hexdigest()
        self.assertEqual(verification["decoded_csv_sha256"], digest, "verify.json was made for another decoded.csv")
        self.assertTrue(verification["ok"])


if __name__ == "__main__":
    unittest.main()
