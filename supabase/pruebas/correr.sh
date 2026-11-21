#!/usr/bin/env sh
# Corre la migración y sus pruebas en un Postgres desechable (Docker) con el simulador de Supabase.
#   sh supabase/pruebas/correr.sh            (desde la raíz del repo; en Git Bash funciona igual)
set -eu
cd "$(dirname "$0")/../.."
NOMBRE=blindaje-supabase-prueba
docker rm -f "$NOMBRE" >/dev/null 2>&1 || true
docker run -d --name "$NOMBRE" -e POSTGRES_PASSWORD=prueba postgres:16.6 >/dev/null
trap 'docker rm -f "$NOMBRE" >/dev/null 2>&1' EXIT
until docker exec "$NOMBRE" pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
sleep 1
for f in supabase/pruebas/simulador_supabase.sql supabase/migrations/*.sql supabase/pruebas/pruebas_auth_roles.sql; do
  echo "→ $f"
  docker exec -i "$NOMBRE" psql -q -v ON_ERROR_STOP=1 -U postgres -d postgres < "$f"
done
