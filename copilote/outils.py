"""Accès en lecture seule à Grafana via le serveur MCP officiel (mcp-grafana)."""
import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVICES = ("wordpress", "mysql")
TAILLE_MAX = 3500  # borne le coût et la taille du contexte
DELAI_S = 30
FENETRE_LOGS = timedelta(minutes=10)


def _alleger(texte: str) -> str:
    """Retire les liens et conseils ajoutés par le serveur, inutiles au modèle."""
    try:
        donnees = json.loads(texte)
        donnees.pop("exploreUrl", None)
        donnees.pop("hints", None)
        return json.dumps(donnees, ensure_ascii=False, separators=(",", ":"))
    except (ValueError, AttributeError, TypeError):
        return texte


def _rfc3339(instant: datetime) -> str:
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Grafana:
    def __init__(self, session: ClientSession, depuis: datetime | None = None):
        self.session = session
        self.depuis = depuis  # ignore les logs antérieurs à l'incident évalué

    async def _appel(self, nom: str, arguments: dict) -> str:
        try:
            resultat = await asyncio.wait_for(self.session.call_tool(nom, arguments), DELAI_S)
        except TimeoutError:
            return f"ERREUR : pas de réponse de Grafana en {DELAI_S} s"
        texte = "\n".join(getattr(c, "text", "") for c in resultat.content)
        if getattr(resultat, "isError", getattr(resultat, "is_error", False)):
            return f"ERREUR : {texte[:500]}"
        return _alleger(texte)[:TAILLE_MAX]

    async def metrique(self, promql: str) -> str:
        return await self._appel("query_prometheus", {
            "datasourceUid": "prometheus", "expr": promql,
            "queryType": "instant", "endTime": "now"})

    async def logs(self, service: str, filtre: str = "") -> str:
        if service not in SERVICES:
            return f"ERREUR : service inconnu, choisir parmi {SERVICES}"
        debut = datetime.now(timezone.utc) - FENETRE_LOGS
        if self.depuis:
            debut = max(debut, self.depuis)
        requete = f'{{service="{service}"}}'
        if filtre:
            requete += f" |~ {json.dumps(filtre)}"
        return await self._appel("query_loki_logs", {
            "datasourceUid": "loki", "logql": requete, "limit": 25,
            "startRfc3339": _rfc3339(debut),
            "endRfc3339": _rfc3339(datetime.now(timezone.utc)),
            "format": "compact"})


@asynccontextmanager
async def ouvrir_grafana(depuis: datetime | None = None):
    env = {**os.environ}
    env.setdefault("GRAFANA_URL", "http://localhost:3000")
    parametres = StdioServerParameters(
        command="mcp-grafana",
        args=["--disable-write", "--enabled-tools", "prometheus,loki", "--log-level", "error", "--usage-stats", "disabled"],
        env=env)
    async with stdio_client(parametres) as (lecture, ecriture):
        async with ClientSession(lecture, ecriture) as session:
            await session.initialize()
            yield Grafana(session, depuis)
