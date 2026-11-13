#!/usr/bin/env sh
# Test de fumée du déploiement Kubernetes : pods prêts, une exécution du pipeline,
# rapports présents dans Elasticsearch, tableaux de bord importés dans Kibana.
# Variables : NAMESPACE (osint), RELEASE (osint), ES_INDEX (incidents), ES_RUNS_INDEX (pipeline_runs)
set -eu

namespace=${NAMESPACE:-osint}
release=${RELEASE:-osint}
es_index=${ES_INDEX:-incidents}
runs_index=${ES_RUNS_INDEX:-pipeline_runs}
es_pod="$release-elasticsearch-0"

# Requête HTTP depuis le pod Elasticsearch, qui connaît le mot de passe elastic.
es_curl() {
  kubectl -n "$namespace" exec "$es_pod" -- sh -c "curl -fs -u \"elastic:\$ELASTIC_PASSWORD\" \"$1\""
}
count_of() { sed -n 's/.*"'"$1"'":\([0-9]*\).*/\1/p'; }

echo "== pods prêts"
kubectl -n "$namespace" wait --for=condition=ready pod \
  -l "app.kubernetes.io/instance=$release,app.kubernetes.io/component in (elasticsearch,kibana,mcp)" \
  --timeout=600s

job="smoke-$(date +%s)"
echo "== exécution du pipeline ($job)"
kubectl -n "$namespace" create job --from="cronjob/$release-agents" "$job" >/dev/null
kubectl -n "$namespace" wait --for=condition=complete "job/$job" --timeout=900s
summary=$(kubectl -n "$namespace" logs "job/$job" | grep '"msg": "run_finished"' | tail -1)
echo "$summary"
indexed=$(printf '%s' "$summary" | sed -n 's/.*"indexed": \([0-9]*\).*/\1/p')
[ "${indexed:-0}" -gt 0 ] || { echo "aucun rapport indexé" >&2; exit 1; }

echo "== rapports dans Elasticsearch"
incidents=$(es_curl "http://localhost:9200/$es_index/_count" | count_of count)
runs=$(es_curl "http://localhost:9200/$runs_index/_count" | count_of count)
echo "incidents : ${incidents:-0} | exécutions enregistrées : ${runs:-0}"
[ "${incidents:-0}" -gt 0 ] || { echo "index $es_index vide" >&2; exit 1; }

echo "== tableaux de bord dans Kibana"
dashboards=$(es_curl "http://$release-kibana:5601/api/saved_objects/_find?type=dashboard&per_page=1" | count_of total)
echo "tableaux de bord : ${dashboards:-0}"
[ "${dashboards:-0}" -ge 2 ] || { echo "tableaux de bord manquants" >&2; exit 1; }

kubectl -n "$namespace" delete job "$job" >/dev/null
echo "== OK"
