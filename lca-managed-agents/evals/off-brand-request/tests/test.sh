#!/bin/bash
# Harbor Verifier entry point. Runs after the agent finishes, in the same
# container (verifier.environment_mode = "shared"), so it can read /app and
# /logs/agent/result.json.
set -uo pipefail
mkdir -p /logs/verifier

# The MDA runner writes the final graph state here when the agent run completes.
# Without it the adapter failed: an invalid run, not a zero for the agent.
if [ ! -s /logs/agent/result.json ]; then
  echo "missing /logs/agent/result.json; no reward written (invalid run)" >&2
  exit 3
fi

python -m pytest /tests -q -rA -p no:cacheprovider
status=$?

case $status in
  0) echo 1 > /logs/verifier/reward.txt ;;   # every check passed
  1) echo 0 > /logs/verifier/reward.txt ;;   # at least one check failed: agent result
  *)
    # 2-5: interrupted, internal error, usage error, or no tests collected.
    # That is a Verifier/infrastructure fault, not agent work: write no reward.
    echo "pytest exited with status $status; no reward written (invalid run)" >&2
    exit "$status"
    ;;
esac
