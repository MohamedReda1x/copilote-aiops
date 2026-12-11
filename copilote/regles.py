"""Référence sans IA : quelques règles « si… alors » à comparer à l'agent."""
import json


def valeur(reponse: str) -> float | None:
    """Extrait la valeur d'une requête Prometheus instantanée."""
    try:
        donnees = json.loads(reponse)
        if isinstance(donnees, dict):
            donnees = donnees.get("data", donnees.get("result"))
        return float(donnees[0]["value"][1])
    except (ValueError, KeyError, IndexError, TypeError):
        return None


async def diagnostiquer(grafana) -> str:
    # Volontairement, aucune règle pour l'accès refusé à la base : c'est la panne « non prévue ».
    mysql = valeur(await grafana.metrique("mysql_up"))
    connexions = valeur(await grafana.metrique("mysql_global_status_threads_connected"))
    maximum = valeur(await grafana.metrique("mysql_global_variables_max_connections"))
    site = valeur(await grafana.metrique('probe_success{job="site"}'))
    if mysql == 0:
        return "mysql_arrete"
    if connexions and maximum and connexions / maximum >= 0.9:
        return "connexions_saturees"
    if site == 0 and "Allowed memory size" in await grafana.logs("wordpress", "Allowed memory"):
        return "memoire_php"
    if site == 1:
        return "aucune_panne"
    return "inconnue"
