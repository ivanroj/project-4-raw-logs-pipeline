#!/usr/bin/env bash
# Shared helpers of the bash scripts. Sourced, not executed.

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

die() {
  echo "ERROR: $*" >&2
  exit 1
}

# Reads KEY=value lines from config.local.env and config.env. A variable that
# is already set is left alone, which gives the priority
# environment > config.local.env > config.env.
load_config() {
  local file line key
  for file in "$ROOT/config.local.env" "$ROOT/config.env"; do
    [ -f "$file" ] || continue
    while IFS= read -r line || [ -n "$line" ]; do
      line="${line%$'\r'}"
      case "$line" in "" | "#"*) continue ;; esac
      key="${line%%=*}"
      [[ "$key" =~ ^[A-Z][A-Z0-9_]*$ ]] || die "$file: cannot parse line: $line"
      [ -n "${!key+set}" ] || export "$key=${line#*=}"
    done < "$file"
  done
}

# Stops early on parameters that would make cast fail or fetch too much.
check_config() {
  local name
  for name in CHAIN_ID FORK_BLOCK ANVIL_PORT FROM_BLOCK TO_BLOCK QUERY_SIZE; do
    [[ "${!name:-}" =~ ^[0-9]+$ ]] || die "$name must be a whole number, got '${!name:-}'"
  done
  [[ "${CONTRACT:-}" =~ ^0x[0-9a-fA-F]{40}$ ]] || die "CONTRACT is not an address: '${CONTRACT:-}'"
  [ -n "${SEPOLIA_RPC_URL:-}" ] || die "SEPOLIA_RPC_URL is empty"
  [ -n "${DATA_DIR:-}" ] || die "DATA_DIR is empty"
  [ "$QUERY_SIZE" -ge 1 ] || die "QUERY_SIZE must be at least 1"
  [ "$FROM_BLOCK" -ge 1 ] || die "FROM_BLOCK must be at least 1: verify.py reads the state of the block before it"
  [ "$FROM_BLOCK" -le "$TO_BLOCK" ] || die "FROM_BLOCK ($FROM_BLOCK) is above TO_BLOCK ($TO_BLOCK)"
  [ "$TO_BLOCK" -le "$FORK_BLOCK" ] ||
    die "TO_BLOCK ($TO_BLOCK) is above FORK_BLOCK ($FORK_BLOCK): the fork has no such blocks"
  LOCAL_RPC="http://127.0.0.1:$ANVIL_PORT"
}

# Host name of an RPC URL: a URL may carry an API key and is never printed whole.
rpc_host() {
  local rest="${1#*://}"
  rest="${rest%%/*}"
  echo "${rest##*@}"
}

# Foundry installs itself into ~/.foundry/bin, which non-interactive shells
# often do not have in PATH. Sets PYTHON to the first working interpreter.
find_tools() {
  local tool candidate
  command -v cast > /dev/null 2>&1 || PATH="$HOME/.foundry/bin:$PATH"
  for tool in cast anvil; do
    command -v "$tool" > /dev/null 2>&1 || die "$tool not found: install Foundry (https://getfoundry.sh)"
  done
  for candidate in "${PYTHON:-}" python python3; do
    [ -n "$candidate" ] || continue
    if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 8))' > /dev/null 2>&1; then
      PYTHON="$candidate"
      return 0
    fi
  done
  die "Python 3.8+ not found (tried: python, python3)"
}
