"""Commandes Docker et liste fermée des actions de réparation."""
import subprocess
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
CONF_PANNE_PHP = "/etc/apache2/conf-enabled/zz-panne.conf"


def compose(*args: str) -> str:
    r = subprocess.run(["docker", "compose", *args], cwd=RACINE, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=180)
    if r.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)} : {r.stderr.strip()}")
    return r.stdout


def demarrer_mysql():
    compose("start", "mysql")


def redemarrer_mysql():
    compose("restart", "mysql")


def restaurer_memoire_php():
    compose("exec", "-T", "wordpress", "rm", "-f", CONF_PANNE_PHP)
    compose("exec", "-T", "wordpress", "apache2ctl", "-k", "graceful")


# Le modèle ne peut déclencher que ces fonctions : aucun shell libre.
ACTIONS = {f.__name__: f for f in (demarrer_mysql, redemarrer_mysql, restaurer_memoire_php)}

# Action autorisée pour chaque cause. None = à traiter par un humain.
ACTION_PAR_CAUSE = {
    "mysql_arrete": "demarrer_mysql",
    "connexions_saturees": "redemarrer_mysql",
    "memoire_php": "restaurer_memoire_php",
    "acces_bdd_refuse": None,
    "aucune_panne": None,
    "inconnue": None,
}

# Constat indépendant du modèle exigé avant chaque action : requête PromQL et condition.
PRECONDITION = {
    "demarrer_mysql": ("mysql_up", lambda v: v == 0),
    "redemarrer_mysql": ("mysql_global_status_threads_connected"
                         " / mysql_global_variables_max_connections", lambda v: v >= 0.9),
    "restaurer_memoire_php": ('probe_success{job="site"}', lambda v: v == 0),
}


def verifier_action(cause: str, action: str) -> tuple[str | None, str | None]:
    """Retourne (action autorisée, action refusée)."""
    if action in ("", "aucune"):
        return None, None
    if action in ACTIONS and ACTION_PAR_CAUSE.get(cause) == action:
        return action, None
    return None, action
