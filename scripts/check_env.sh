#!/usr/bin/env bash
# Checks what the pipeline needs before the first run: the tools, the port and
# both RPC endpoints. Changes nothing; exits with 1 if the pipeline cannot work.
set -uo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load_config
check_config
find_tools
cd "$ROOT"

failed=0
line() {
  printf '[check] %-34s %s\n' "$1" "$2"
}

line "bash" "$BASH_VERSION"
line "python (command: $PYTHON)" "$("$PYTHON" --version 2>&1)"
line "cast" "$(cast --version | head -n 1)"
line "anvil" "$(anvil --version | head -n 1)"

if node_chain="$(cast chain-id --rpc-url "$LOCAL_RPC" 2> /dev/null)"; then
  line "port $ANVIL_PORT" "a node with chain id $node_chain answers here; a usable fork will be reused"
elif (exec 3<> "/dev/tcp/127.0.0.1/$ANVIL_PORT") 2> /dev/null; then
  line "port $ANVIL_PORT" "BUSY: another program listens here, set another ANVIL_PORT"
  failed=1
else
  line "port $ANVIL_PORT" "free"
fi

# The three things the pipeline needs from an RPC: the right chain, the state
# of the block before the range and the logs of old blocks.
check_rpc() {
  local url="$1" name answer last
  name="RPC $(rpc_host "$url")"
  last=$((FROM_BLOCK + 99))
  [ "$last" -le "$TO_BLOCK" ] || last="$TO_BLOCK"
  if ! answer="$(cast chain-id --rpc-url "$url" 2> /dev/null)"; then
    line "$name" "FAIL: no answer"
  elif [ "$answer" != "$CHAIN_ID" ]; then
    line "$name" "FAIL: chain id $answer, expected $CHAIN_ID"
  elif ! cast balance "$CONTRACT" --block "$((FROM_BLOCK - 1))" --rpc-url "$url" > /dev/null 2>&1; then
    line "$name" "FAIL: no state at block $((FROM_BLOCK - 1)), the history is pruned"
  elif ! cast logs --rpc-url "$url" --address "$CONTRACT" --from-block "$FROM_BLOCK" --to-block "$last" \
    --json > /dev/null 2>&1; then
    line "$name" "FAIL: no logs for blocks $FROM_BLOCK..$last"
  else
    line "$name" "OK: chain id, old state, old logs"
    return 0
  fi
  return 1
}

usable=0
for url in "$SEPOLIA_RPC_URL" "${SEPOLIA_RPC_URL_FALLBACK:-}"; do
  [ -n "$url" ] || continue
  if check_rpc "$url"; then usable=$((usable + 1)); fi
done
[ "$usable" -gt 0 ] || failed=1

if [ "$failed" = 0 ]; then
  echo "[check] ready: bash scripts/run_pipeline.sh"
else
  echo "[check] NOT ready: fix the lines marked FAIL or BUSY" >&2
  exit 1
fi
