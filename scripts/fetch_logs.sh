#!/usr/bin/env bash
# cast logs -> data/raw_logs.json
# Saves the raw event logs of CONTRACT for blocks FROM_BLOCK..TO_BLOCK exactly
# as `cast logs --json` prints them. Reads the local Anvil fork, which must be
# running already (scripts/run_pipeline.sh starts it). Parameters: config.env.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load_config
check_config
find_tools
cd "$ROOT"

OUT="$DATA_DIR/raw_logs.json"
PART="$ROOT/.tmp/raw_logs.part.json"
mkdir -p "$DATA_DIR" "$ROOT/.tmp"
trap 'rm -f "$PART"' EXIT

chain_id="$(cast chain-id --rpc-url "$LOCAL_RPC" 2> /dev/null)" ||
  die "no node answers at $LOCAL_RPC: start the Anvil fork (see README) or run scripts/run_pipeline.sh"
[ "$chain_id" = "$CHAIN_ID" ] || die "node at $LOCAL_RPC has chain id $chain_id, expected $CHAIN_ID"
head_block="$(cast block-number --rpc-url "$LOCAL_RPC")"
[ "$head_block" -ge "$TO_BLOCK" ] ||
  die "node at $LOCAL_RPC is at block $head_block, below TO_BLOCK ($TO_BLOCK)"

echo "[fetch] contract $CONTRACT, blocks $FROM_BLOCK..$TO_BLOCK, node $LOCAL_RPC"

# On failure cast prints a JSON error envelope to stdout and exits with 1,
# so the output goes to a temporary file and replaces OUT only after checks.
# Public RPCs fail now and then, hence up to three attempts.
attempt=1
until cast logs --rpc-url "$LOCAL_RPC" --address "$CONTRACT" \
  --from-block "$FROM_BLOCK" --to-block "$TO_BLOCK" \
  --query-size "$QUERY_SIZE" --json > "$PART"; do
  echo "cast logs failed (attempt $attempt of 3), its output:" >&2
  head -c 2000 "$PART" >&2
  echo >&2
  [ "$attempt" -lt 3 ] || die "logs were not fetched, $OUT is left untouched"
  attempt=$((attempt + 1))
  sleep 3
done

count="$("$PYTHON" -c '
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    logs = json.load(f)
if not isinstance(logs, list) or not all(isinstance(x, dict) and "topics" in x for x in logs):
    sys.exit("not a JSON array of logs")
print(len(logs))
' "$PART")" || die "cast output is not a JSON array of logs, $OUT is left untouched"
count="${count%$'\r'}"
[ "$count" -gt 0 ] || die "0 logs in the range: check CONTRACT, FROM_BLOCK and TO_BLOCK"

mv -f "$PART" "$OUT"
echo "[fetch] saved $count logs to $OUT ($(wc -c < "$OUT" | tr -d ' ') bytes)"
