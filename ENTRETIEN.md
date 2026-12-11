# À savoir expliquer avant de mettre le projet sur le CV

1. Différence entre métriques (Prometheus) et logs (Loki), et rôle d'Alloy.
2. Pourquoi `mysql_up` peut valoir 1 alors que le site est en panne.
3. Ce que fait chaque nœud du graphe, et comment `interrupt` suspend puis reprend l'exécution.
4. Pourquoi le garde-fou est dans le code et pas seulement dans la consigne.
5. Pourquoi comparer à des règles : quand un LLM est-il inutile ?
6. Limites de 20 essais : écart non significatif possible, pannes artificielles.
7. Ce que tu changerais en production (secrets, droits, alertes automatiques, volumes de logs).

Exercice conseillé : ajoute toi-même un scénario `disque_plein` ou `extension_defaillante`
(panne dans `labo.py`, cause dans `actions.py`), puis relance l'évaluation.
