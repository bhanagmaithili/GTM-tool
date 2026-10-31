#!/usr/bin/env bash
# Spec 31.15 step 4: a fresh production dump with a manifest in the same layout as the reference one. Only reads from production.
#   KUBECONFIG=... scripts/backup_prod_postgres.sh [out_dir]
# Then upload both files to the "GTM CRM prod backups" folder and delete the local copies: the dump holds customer and user data,
# including email connection records, so it never goes anywhere else (spec 31.15 step 8).
set -euo pipefail

NAMESPACE="${NAMESPACE:-gtm-prod}"
POD="${POD:-gtm-postgresql-0}"
DATABASE="${DATABASE:-beacon}"
DB_USER="${DB_USER:-beacon}"
OUT_DIR="${1:-$(mktemp -d)}"
STAMP="$(date -u +%Y%m%d-%H%M%SZ)"
DUMP="$OUT_DIR/beacon-prod-$STAMP.dump"
MANIFEST="$OUT_DIR/beacon-prod-$STAMP.txt"
PG_ENV='export PGPASSWORD="$(cat /opt/bitnami/postgresql/secrets/password)"; export PATH=/opt/bitnami/postgresql/bin:$PATH'

inside() { kubectl -n "$NAMESPACE" exec "pod/$POD" -- bash -lc "$PG_ENV; $1"; }
sql() { inside "psql -U $DB_USER -d $DATABASE -Atc \"$1\""; }

umask 077
mkdir -p "$OUT_DIR"
inside "pg_dump -U $DB_USER -d $DATABASE -Fc --no-owner --no-acl" > "$DUMP"

ALEMBIC="$(sql 'select version_num from alembic_version')"
IMAGE="$(kubectl -n "$NAMESPACE" get deploy gtm-backend-deployment -o jsonpath='{.spec.template.spec.containers[0].image}' | sed 's#.*:##')"
PG_INFO="$(sql 'show server_version')"
DISK="$(sql "select pg_size_pretty(pg_database_size('$DATABASE'))")"
SIZE="$(wc -c < "$DUMP" | tr -d ' ')"
SHA="$(shasum -a 256 "$DUMP" | cut -d' ' -f1)"
TABLES="$(sql "select table_schema || '.' || table_name from information_schema.tables where table_schema = 'public' and table_type = 'BASE TABLE' order by 1")"

{
  echo "created_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "namespace=$NAMESPACE pod=$POD database=$DATABASE (PostgreSQL $PG_INFO, $DISK on disk)"
  echo "alembic_version=$ALEMBIC prod_image=$IMAGE"
  echo "format=pg_dump custom (-Fc) --no-owner --no-acl"
  echo "size_bytes=$SIZE sha256=$SHA"
  echo "restore_example=pg_restore --clean --if-exists --no-owner --no-acl -U $DB_USER -d $DATABASE $(basename "$DUMP")"
  echo
  echo "# row counts"
  for table in $TABLES; do
    echo "$table=$(sql "select count(*) from $table")"
  done
} > "$MANIFEST"

echo "Wrote $DUMP ($SIZE bytes)"
echo "Wrote $MANIFEST"
echo "sha256 $SHA"
echo "Upload both to the GTM CRM prod backups folder, then delete them here."
