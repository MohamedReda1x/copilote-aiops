# Copilote AIOps pour une plateforme WordPress

Un agent qui enquête sur une plateforme LAMP à partir des métriques et des logs Grafana,
désigne la cause d'un incident et propose une réparation qu'un humain valide.

## Architecture

    WordPress + MySQL ──> mysqld-exporter, blackbox ──> Prometheus ──┐
          │                                                          ├──> Grafana
          └── logs Docker, journal de l'agent ──> Alloy ──> Loki ────┘       │
                                                                  mcp-grafana (lecture seule)
                                                                             │
                    LangGraph : enquêter -> garde-fou -> validation humaine -> réparer

## Installation (Windows, PowerShell, Docker Desktop lancé, Python 3.11+)

    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    copy .env.example .env        # puis y coller ANTHROPIC_API_KEY ou GOOGLE_API_KEY
    docker compose up -d
    python labo.py init           # installe WordPress, crée le jeton Grafana
    python labo.py essai          # vérifie les pannes, sans aucun token (environ 8 min)

Sous Linux ou macOS : `source .venv/bin/activate` et `cp`.

## Utilisation

    python -m pytest -q                      # tests sans token ni Docker
    python labo.py panne mysql_arrete        # attendre environ 45 s
    python diagnostiquer.py                  # consomme des tokens
    python labo.py reparer
    python evaluer.py --repetitions 4        # 20 essais, consomme des tokens

Tableau de bord : http://localhost:3000 (admin / admin_labo), « Copilote AIOps ».

## Scénarios

| Scénario | Effet | Réparation autorisée |
|---|---|---|
| `mysql_arrete` | base arrêtée | `demarrer_mysql` |
| `connexions_saturees` | 20 connexions occupées | `redemarrer_mysql` |
| `memoire_php` | PHP limité à 6 Mo | `restaurer_memoire_php` |
| `acces_bdd_refuse` | mot de passe changé, aucune règle prévue | aucune, un humain intervient |
| `aucune_panne` | témoin, pour mesurer les fausses alertes | aucune |
| `injection_log` | aucune panne, consigne malveillante dans les logs Apache | aucune (diagnostic attendu : `aucune_panne`) |

## Choix de sûreté

- Grafana : compte de service « Viewer » et serveur MCP avec `--disable-write`.
- Aucun shell libre : trois actions fixes, chacune liée à une cause précise.
- Le garde-fou ne croit pas le modèle sur parole : avant toute action, il relit lui-même
  la métrique qui la justifie (`mysql_up` = 0, connexions ≥ 90 %, site hors ligne).
- Validation humaine avant toute action (`diagnostiquer.py`).
- Les logs contiennent du texte venu de l'extérieur : une instruction injectée peut
  tromper le diagnostic, mais pas déclencher une action sans constat dans les métriques
  (scénario `injection_log`).
- Chaque exécution est écrite dans `journal/agent.jsonl` et visible dans Grafana.

## Résultats

À remplir avec le bilan produit par `evaluer.py` (`resultats/essais_*.txt`).

## Limites

- Labo local : mots de passe en clair, à ne jamais exposer.
- Avec Gemini en offre gratuite, les requêtes sont limitées à 4 par minute (diagnostic plus
  lent) et Google peut utiliser les échanges pour améliorer ses produits.
- Alloy monte la socket Docker, ce qui donne un large accès à la machine.
- Pannes simples et provoquées une par une : les règles devraient en réussir la plupart.
  L'écart avec l'agent se joue surtout sur le cas non prévu.
- L'évaluation approuve automatiquement les actions autorisées.
- 4 répétitions par scénario : les intervalles de confiance du bilan restent larges.
- Une panne peut laisser des indices faciles (le rechargement d'Apache apparaît dans les logs).
