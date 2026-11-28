#!/usr/bin/env bash
# The whole pipeline with one command:
#   Anvil fork -> fetch_logs.sh -> decode.py -> verify.py
# Starts Anvil on SEPOLIA_RPC_URL, or on SEPOLIA_RPC_URL_FALLBACK if the first
# one does not work, and stops it at the end. A usable fork that already
# answers on ANVIL_PORT is taken as is and left running.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
load_config
check_config
find_tools
cd "$ROOT"
export PYTHONUNBUFFERED=1

ANVIL_LOG="$ROOT/.tmp/anvil.log"
ANVIL_PID=""
mkdir -p "$ROOT/.tmp"

stop_anvil() {
  [ -n "$ANVIL_PID" ] || return 0
  kill "$ANVIL_PID" 2> /dev/null || true
  wait "$ANVIL_PID" 2> /dev/null || true
  ANVIL_PID=""
  echo "[pipeline] Anvil stopped"
}
trap stop_anvil EXIT

# Host name of an RPC URL: a URL may carry an API key and is never printed whole.
rpc_host() {
  local rest="${1#*://}"
  rest="${rest%%/*}"
  echo "${rest##*@}"
}

# A fork is usable when it is on the right chain, has reached TO_BLOCK and its
# upstream RPC still serves the state before the range, which verify.py reads.
fork_is_usable() {
  local chain_id head
  chain_id="$(cast chain-id --rpc-url "$LOCAL_RPC" 2> /dev/null)" || return 1
  head="$(cast block-number --rpc-url "$LOCAL_RPC" 2> /dev/null)" || return 1
  [ "$chain_id" = "$CHAIN_ID" ] && [ "$head" -ge "$TO_BLOCK" ] || return 1
  cast balance "$CONTRACT" --block "$((FROM_BLOCK - 1))" --rpc-url "$LOCAL_RPC" > /dev/null 2>&1
}

# Starts Anvil on the given RPC. Fails when Anvil exits (bad RPC, busy port),
# does not answer in 30 seconds or the fork is not usable; the reason is
# taken from its log.
start_anvil() {
  local upstream="$1" attempt reason
  NO_COLOR=1 anvil --fork-url "$upstream" --fork-block-number "$FORK_BLOCK" --port "$ANVIL_PORT" \
    > "$ANVIL_LOG" 2>&1 &
  ANVIL_PID=$!
  for ((attempt = 0; attempt < 60; attempt++)); do
    kill -0 "$ANVIL_PID" 2> /dev/null || break
    if cast chain-id --rpc-url "$LOCAL_RPC" > /dev/null 2>&1; then
      fork_is_usable && return 0
      break
    fi
    sleep 0.5
  done
  reason="$(grep -i -m 3 "error" "$ANVIL_LOG" | cut -c 1-300 || true)"
  echo "[pipeline] Anvil is not usable with $(rpc_host "$upstream"):" >&2
  echo "${reason//"$upstream"/<RPC URL>}" >&2
  stop_anvil
  return 1
}

echo "[pipeline] contract $CONTRACT, blocks $FROM_BLOCK..$TO_BLOCK"
if cast chain-id --rpc-url "$LOCAL_RPC" > /dev/null 2>&1; then
  fork_is_usable ||
    die "node at $LOCAL_RPC is not a usable fork (wrong chain, low block or no history): stop it or change ANVIL_PORT"
  echo "[pipeline] using the fork that already runs at $LOCAL_RPC, it is left running"
else
  for upstream in "$SEPOLIA_RPC_URL" "${SEPOLIA_RPC_URL_FALLBACK:-}"; do
    [ -n "$upstream" ] || continue
    echo "[pipeline] starting Anvil: fork of $(rpc_host "$upstream") at block $FORK_BLOCK, port $ANVIL_PORT"
    if start_anvil "$upstream"; then break; fi
  done
  [ -n "$ANVIL_PID" ] ||
    die "Anvil did not start: free the port or change ANVIL_PORT, or put a working RPC into SEPOLIA_RPC_URL"
fi

bash scripts/fetch_logs.sh
"$PYTHON" scripts/decode.py
"$PYTHON" scripts/verify.py
stop_anvil
echo "[pipeline] done: $DATA_DIR/raw_logs.json, $DATA_DIR/decoded.csv, $DATA_DIR/summary.json"
