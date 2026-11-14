#!/usr/bin/env sh
# Déploie la pile complète sur un cluster kind local : cluster, image, Secret et ConfigMap, chart Helm.
# Usage : scripts/deploy_kind.sh [options helm supplémentaires, ex. --set mode=record]
# Variables : KIND_CLUSTER (osint), NAMESPACE (osint), IMAGE (osint-risk:local)
set -eu

here=$(cd "$(dirname "$0")/.." && pwd)
cluster=${KIND_CLUSTER:-osint}
namespace=${NAMESPACE:-osint}
image=${IMAGE:-osint-risk:local}
release=osint

[ -f "$here/.env" ] || {
  echo ".env manquant : copier .env.example et renseigner ES_PASSWORD et KIBANA_PASSWORD" >&2
  exit 1
}

# Données rejouées : data/demo (publiées) par défaut, ou REPLAY_HOST_DIR=data/replay/<date>.
# Le montage est fixé à la création du cluster : en changer impose `make undeploy` puis `make deploy`.
replay_dir="$here/${REPLAY_HOST_DIR:-data/demo}"
mkdir -p "$replay_dir"
# Sous Git Bash (Windows), Docker attend un chemin Windows pour le montage.
if command -v cygpath >/dev/null 2>&1; then
  replay_dir=$(cygpath -m "$replay_dir")
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

if ! kind get clusters 2>/dev/null | grep -qx "$cluster"; then
  echo "== création du cluster kind « $cluster »"
  sed "s|__REPLAY_DIR__|$replay_dir|" "$here/deploy/kind/cluster.yaml" > "$work/cluster.yaml"
  kind create cluster --name "$cluster" --config "$work/cluster.yaml"
fi
kubectl config use-context "kind-$cluster" >/dev/null

# Chargement d'une image locale dans le nœud, sans registre. Export limité à linux/amd64 :
# avec le magasin containerd de Docker, `kind load docker-image` échoue sur l'index multi-plateformes.
load_image() {
  echo "== chargement de $1 dans le nœud"
  docker save --platform linux/amd64 -o "$work/image.tar" "$1"
  kind load image-archive --name "$cluster" "$work/image.tar"
}

echo "== construction de l'image $image"
docker build -f "$here/docker/Dockerfile" -t "$image" "$here"
load_image "$image"

# Les images Elastic déjà présentes en local sont chargées aussi : rien à retélécharger.
for img in $(grep -ho 'docker.elastic.co/[^ ]*' "$here/deploy/helm/osint/values.yaml"); do
  if docker image inspect "$img" >/dev/null 2>&1; then
    load_image "$img"
  fi
done

echo "== espace de noms, Secret (depuis .env) et ConfigMap (tableaux de bord)"
kubectl create namespace "$namespace" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "$namespace" create secret generic osint-env --from-env-file="$here/.env" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
kubectl -n "$namespace" create configmap osint-dashboards \
  --from-file="$here/kibana/dashboards.ndjson" --from-file="$here/scripts/kibana_import.sh" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null

echo "== déploiement Helm « $release »"
helm upgrade --install "$release" "$here/deploy/helm/osint" -n "$namespace" --wait --timeout 15m "$@"
