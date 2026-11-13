#!/usr/bin/env sh
# Importe les vues de données et les deux tableaux de bord dans Kibana.
# Usage : scripts/kibana_import.sh [fichier.ndjson]
# Lit KIBANA_URL, ES_USER et ES_PASSWORD dans l'environnement, ou dans .env à la racine.
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
file=${1:-"$here/kibana/dashboards.ndjson"}

if [ -f "$here/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$here/.env"
  set +a
fi

: "${KIBANA_URL:=http://localhost:5601}"
: "${ES_USER:=elastic}"
: "${ES_PASSWORD:?ES_PASSWORD manquant}"

echo "attente de Kibana ($KIBANA_URL)"
for _ in $(seq 1 60); do
  if curl -fs "$KIBANA_URL/api/status" | grep -q '"level":"available"'; then
    break
  fi
  sleep 5
done

response=$(curl -fs -u "$ES_USER:$ES_PASSWORD" -H "kbn-xsrf: true" \
  -F "file=@$file" "$KIBANA_URL/api/saved_objects/_import?overwrite=true")
echo "$response"
echo "$response" | grep -q '"success":true' || { echo "import échoué" >&2; exit 1; }
echo "tableaux de bord importés : $KIBANA_URL/app/dashboards"
