"""Usage : python diagnostiquer.py"""
import asyncio

from dotenv import load_dotenv

from copilote.agent import lancer, modele_reel
from copilote.outils import ouvrir_grafana


def demander(proposition: dict) -> bool:
    print(f"\nCause   : {proposition['cause']}\nPreuves : {proposition['preuves']}")
    return input(f"Exécuter « {proposition['action']} » ? [o/N] ").strip().lower() == "o"


async def main():
    load_dotenv()
    async with ouvrir_grafana() as grafana:
        etat = await lancer(modele_reel(), grafana, demander)
    for cle in ("cause", "preuves", "action_proposee", "action_refusee", "motif_refus", "executee",
                "duree_s", "cout_usd"):
        print(f"{cle:16}: {etat.get(cle)}")


if __name__ == "__main__":
    asyncio.run(main())
