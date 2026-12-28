#!/usr/bin/env bash
# Creates one GitHub issue per "## Dn-n:" section in backlog.md. Safe to run again: existing titles are skipped.
# Needs the GitHub CLI, signed in (gh auth login). Run it inside your repository.
set -euo pipefail
file="${1:-$(dirname "$0")/backlog.md}"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
awk -v dir="$work" '
  /^## D[0-9]+-[0-9]+: / { if (out) close(out); out = sprintf("%s/%03d", dir, ++n); print substr($0, 4) > (out ".title"); close(out ".title"); out = out ".body"; next }
  /^## / { if (out) close(out); out = ""; next }
  out { print > out }
' "$file"
existing="$(gh issue list --state all --limit 500 --json title --jq '.[].title')"
for t in "$work"/*.title; do
  title="$(cat "$t")"
  if grep -Fxq -- "$title" <<<"$existing"; then echo "Exists:  $title"; continue; fi
  day="${title%%-*}"; label="day-${day#D}"
  gh label create "$label" --force >/dev/null
  gh issue create --title "$title" --label "$label" --body-file "${t%.title}.body" >/dev/null
  echo "Created: $title"
done
