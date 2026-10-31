#!/usr/bin/env bash
# Spec 31.15 step 1: check a dump against its manifest before restoring it. Stops at the first difference.
#   scripts/verify_prod_backup.sh beacon-prod-20261031-080532Z.dump beacon-prod-20261031-080532Z.txt
# With a third argument, a Postgres connection string, also compares every table's row count with a restored copy.
set -euo pipefail

DUMP="$1"
MANIFEST="$2"
RESTORED="${3:-}"

want_size="$(sed -n 's/.*size_bytes=\([0-9]*\).*/\1/p' "$MANIFEST")"
want_sha="$(sed -n 's/.*sha256=\([0-9a-f]*\).*/\1/p' "$MANIFEST")"
size="$(wc -c < "$DUMP" | tr -d ' ')"
sha="$(shasum -a 256 "$DUMP" | cut -d' ' -f1)"
[ "$size" = "$want_size" ] || { echo "Size differs: $size, expected $want_size. Stop and tell Rakesh."; exit 1; }
[ "$sha" = "$want_sha" ] || { echo "sha256 differs: $sha, expected $want_sha. Stop and tell Rakesh."; exit 1; }
echo "Size and sha256 match."

if [ -n "$RESTORED" ]; then
  bad=0
  while IFS='=' read -r table count; do
    case "$table" in public.*) ;; *) continue ;; esac
    found="$(psql "$RESTORED" -Atc "select count(*) from $table")"
    if [ "$found" != "$count" ]; then echo "$table: $found rows, expected $count"; bad=1; fi
  done < "$MANIFEST"
  [ "$bad" = 0 ] || { echo "Row counts differ. Stop and tell Rakesh."; exit 1; }
  echo "Row counts match for every table."
fi
