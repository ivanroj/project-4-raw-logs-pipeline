"""Example SQL queries over DATA_DIR/logs.sqlite, each compared with summary.json.

Build the database first:  python scripts/decode.py --sqlite
"""

import json
import sqlite3
import sys

from decode import ROOT, load_config


class SumExact:
    """SQL aggregate sum_exact(): adds decimal strings as Python integers.

    The built-in SUM() would turn amounts into floating point and lose digits.
    """

    def __init__(self):
        self.total = 0

    def step(self, value):
        self.total += int(value)

    def finalize(self):
        return str(self.total)


# A log has up to two addresses; UNION drops the duplicate when both are the same.
TOP_ADDRESSES_SQL = """
SELECT address, COUNT(*) AS logs
FROM (
    SELECT block, log_index, from_address AS address FROM logs WHERE from_address IS NOT NULL
    UNION
    SELECT block, log_index, to_address FROM logs WHERE to_address IS NOT NULL
)
GROUP BY address
ORDER BY logs DESC, LOWER(address)
LIMIT 5
"""

# (title, SQL, the same figures taken from summary.json)
QUERIES = [
    (
        "Logs by event type",
        "SELECT event, COUNT(*) AS logs FROM logs GROUP BY event ORDER BY logs DESC, event",
        lambda summary: [(item["event"], item["logs"]) for item in summary["events"]],
    ),
    (
        "Top-5 addresses by the number of logs they take part in",
        TOP_ADDRESSES_SQL,
        lambda summary: [(item["address"], item["logs"]) for item in summary["top_addresses"][:5]],
    ),
    (
        "Exact sum of amounts by event type, wei",
        "SELECT event, sum_exact(amount_raw) AS total FROM logs GROUP BY event ORDER BY COUNT(*) DESC, event",
        lambda summary: [(item["event"], item["amount_raw_sum"]) for item in summary["events"]],
    ),
    (
        "Logs per hour, UTC",
        "SELECT substr(timestamp_utc, 1, 13) AS hour, COUNT(*) AS logs FROM logs"
        " WHERE timestamp_utc IS NOT NULL GROUP BY hour ORDER BY hour",
        lambda summary: [(item["hour"], item["logs"]) for item in summary["logs_by_hour_utc"]],
    ),
]


def main():
    config = load_config()
    data_dir = ROOT / config["DATA_DIR"]
    database = data_dir / "logs.sqlite"
    if not database.exists():
        raise ValueError(f"{database} not found: run `python scripts/decode.py --sqlite` first")
    with open(data_dir / "summary.json", encoding="utf-8") as file:
        summary = json.load(file)

    connection = sqlite3.connect(str(database))
    connection.create_aggregate("sum_exact", 1, SumExact)
    all_ok = True
    for title, sql, expected in QUERIES:
        rows = connection.execute(sql).fetchall()
        ok = rows == expected(summary)
        all_ok = all_ok and ok
        print(f"--- {title}")
        print(" ".join(sql.split()))
        for row in rows:
            print("    " + "  ".join(str(value) for value in row))
        print(f"    same as summary.json: {'OK' if ok else 'MISMATCH'}")
    connection.close()
    if not all_ok:
        sys.exit("[sql] FAILED: the database does not agree with summary.json")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        sys.exit(f"ERROR: {error}")
