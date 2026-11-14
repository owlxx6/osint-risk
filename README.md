# osint-risk — veille multi-agents des risques naturels au Maroc et en Afrique du Nord

Quatre agents collectent la presse et les sources officielles (USGS, GDACS), évaluent chaque aléa
avec Gemini, le localisent et l'indexent dans Elasticsearch. Kibana affiche la carte des risques
et la supervision du pipeline. Tout tourne en local : Docker Compose pour développer, un chart
Helm sur `kind` pour déployer, Ansible pour préparer la machine.

![Carte des risques dans Kibana](docs/img/kibana-carte-des-risques.png)

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        RSS[Flux RSS de presse]
        USGS[USGS séismes]
        GDACS[GDACS alertes]
        OSM[Nominatim]
    end
    subgraph MCP[Serveur MCP — seule porte vers l'extérieur]
        T1[fetch_feed · fetch_quakes · fetch_alerts · fetch_image]
        T2[geocode]
        T3[search_reports · index_report · record_run]
    end
    subgraph Graphe[Graphe LangGraph]
        C[Collecteur] --> F[Fusion texte + image] --> R[Risque, appels d'outils bornés] --> I[Indexeur]
    end
    Sources --> T1
    OSM --> T2
    T3 --> ES[(Elasticsearch)]
    ES --> K[Kibana]
    Graphe <-->|client MCP| MCP
    F & R -.->|Gemini| G[(Google AI Studio)]
```

| Agent | Rôle | Gemini |
|---|---|---|
| Collecteur | appelle les outils de source, normalise, dédoublonne | non |
| Fusion | juge la pertinence d'un article à partir du texte et de l'image, extrait type d'aléa, lieu, faits | oui, sortie structurée |
| Risque | corrobore avec `search_reports`, `fetch_quakes`, `fetch_alerts` (3 appels au plus), note la gravité de 1 à 5 | oui, appels de fonctions |
| Indexeur | géocode, rapproche d'un incident connu (même type, 50 km, 48 h, texte proche), crée ou fusionne | non |

Chaque exécution écrit aussi une ligne dans l'index `pipeline_runs` : volumes par étape, fusions,
échecs, appels Gemini, durée.

## Modes d'exécution

| `OSINT_MODE` | Réseau | Clé Gemini | Usage |
|---|---|---|---|
| `live` | oui | oui | fonctionnement normal |
| `record` | oui | oui | comme `live`, et enregistre sources et réponses Gemini dans `data/replay/` |
| `replay` | non | non | rejoue les enregistrements : démo et tests reproductibles |

Le rejeu est déterministe : la même exécution en `record` (29 appels Gemini, un peu plus de
3 minutes avec le palier gratuit) et en `replay` (0 appel, 6 secondes) produit les mêmes incidents,
champ pour champ. Dans les données de démo, 6 articles sur la tempête Charles (novembre 2026)
donnent 4 incidents : trois articles, en français et en anglais, décrivent les mêmes coupures
d'électricité à Casablanca et sont fusionnés.

### Données de démo publiées

`data/demo/` contient un enregistrement réel, réduit pour être publiable par
[scripts/publish_demo.py](scripts/publish_demo.py) :

- réponses Gemini, embeddings, recherches et données officielles (USGS, GDACS) gardées telles quelles ;
- flux de presse réduits au titre, au lien, à la date et au chapô fourni par le flux, sans le corps
  des articles ;
- aucune image de presse : la démo tourne avec `FUSION_IMAGES=false`, et l'agent Fusion ne lit que
  le texte. Avec `FUSION_IMAGES=true` dans `.env` (usage privé), il analyse aussi l'image principale
  de l'article.

Le script vérifie que chaque flux réduit redonne exactement les mêmes articles, sans quoi le rejeu
ne retrouverait plus les réponses enregistrées. Les enregistrements bruts (`data/replay/`) ne sont
jamais publiés.

## Démarrer

Prérequis : Docker Desktop (ou Docker Engine), [uv](https://docs.astral.sh/uv/) pour les tests.

```bash
cp .env.example .env        # renseigner ES_PASSWORD et KIBANA_PASSWORD ; GEMINI_API_KEY seulement pour live/record
make up                     # Elasticsearch, Kibana, serveur MCP, tableaux de bord importés
make run                    # une exécution du pipeline (mode replay par défaut)
```

Kibana : <http://localhost:5601> (utilisateur `elastic`, mot de passe `ES_PASSWORD`), tableaux de
bord « OSINT — Carte des risques » et « OSINT — Supervision du pipeline ».

Sans `make` : les commandes complètes sont en tête de [docker/docker-compose.yml](docker/docker-compose.yml).

### Avec une clé Gemini

Créer une clé gratuite sur [Google AI Studio](https://aistudio.google.com/apikey), la coller dans
`.env`, puis `make record` (enregistrement dans `data/replay/<date>`) et `make publish` (nouvelle
version de `data/demo/`). Un enregistrement réutilise les réponses déjà présentes dans son dossier :
on peut l'amorcer avec les flux archivés d'un jour riche en événements et ne demander que le reste à Gemini. Le palier gratuit limite à 10 requêtes par minute (`GEMINI_RPM`).

## Kubernetes local

```bash
make deploy                 # cluster kind, image, Secret depuis .env, ConfigMap, chart Helm
make smoke                  # pods prêts, une exécution, index, tableaux de bord
make demo                   # une exécution immédiate, puis port-forward vers Kibana
```

Le chart [deploy/helm/osint](deploy/helm/osint) crée un StatefulSet Elasticsearch, Kibana, le
serveur MCP, un CronJob agents (toutes les 15 minutes) et un Job post-install qui importe les
tableaux de bord. Les secrets viennent d'un `Secret` créé depuis `.env` au déploiement.

Sur une machine Debian/Ubuntu (WSL2 compris), `make setup` fait tout avec Ansible :
outils, cluster, déploiement, test de fumée.

## Développer

```bash
uv sync
make test                   # pytest + ruff
uv run pytest -m integration   # contre l'Elasticsearch de docker compose
```

Le dépôt contient 89 tests unitaires (HTTP simulé, doublures Gemini et MCP) et 4 tests
d'intégration contre un vrai Elasticsearch. Un hook `pre-commit` lance gitleaks ; la CI rejoue
ruff, pytest, gitleaks, `helm lint` et la construction de l'image.

## Arborescence

```
src/osint/
  mcp_server/   serveur MCP et ses huit outils (sources, géocodage, Elasticsearch)
  agents/       état partagé, les quatre agents, graphe LangGraph
  llm/          client Gemini : limite de débit, reprises, sortie structurée, rejeu
  run.py        une exécution complète, bilan dans les journaux et pipeline_runs
tests/          unitaires et intégration
docker/         Dockerfile, compose de dev, compose complet
deploy/         chart Helm, config kind, playbook Ansible
kibana/         tableaux de bord exportés (.ndjson)
scripts/        import Kibana, déploiement kind, test de fumée
```

## Sources et crédits

Séismes : [USGS](https://earthquake.usgs.gov/) (domaine public). Alertes : [GDACS](https://www.gdacs.org/)
(Commission européenne, Nations unies). Géocodage : [Nominatim](https://nominatim.org/), données
© contributeurs [OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL). Presse : flux RSS
publics de Hespress, Yabiladi et TSA Algérie ; seuls les titres, liens et chapôs fournis par ces flux
sont repris dans les données de démo.

## Limites connues

- Les sources sont peu nombreuses (quatre flux de presse, USGS, GDACS) : certains jours ne
  produisent aucun incident dans la zone surveillée. Plusieurs sites d'information marocains
  bloquent les lecteurs automatiques de leurs flux.
- Le seuil de fusion d'incidents (`merge_min_score`) est une valeur de départ, à calibrer sur plus
  de données.
- La zone surveillée est une boîte géographique (`REGION_BBOX`) qui déborde sur le sud de l'Espagne.
