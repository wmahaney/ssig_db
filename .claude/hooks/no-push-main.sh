#!/bin/bash
command -v jq >/dev/null || { echo "Install jq so this check can run." >&2; exit 2; }
cmd=$(jq -r ".tool_input.command // empty")
echo "$cmd" | grep -qE "\bgit\b[^;&|]*\bpush\b" || exit 0
if echo "$cmd" | grep -qw main || [ "$(git branch --show-current)" = main ]; then echo "Push from a feature branch and open a PR." >&2; exit 2; fi
exit 0
