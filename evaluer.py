"""Usage : python evaluer.py [--repetitions 4]   (consomme des tokens)

Pour chaque essai : panne, diagnostic par les règles, diagnostic et réparation par l'agent.
La validation humaine est automatique ici, uniquement pour mesurer les réparations.
"""
import argparse
import asyncio
import csv
import math
import statistics
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

import labo
from copilote import regles
from copilote.actions import ACTION_PAR_CAUSE, RACINE
from copilote.agent import lancer, modele_reel
from copilote.outils import ouvrir_grafana

CHAMPS = ["essai", "panne", "attendu", "regles", "agent", "regles_ok", "agent_ok",
          "action_proposee", "action_refusee", "executee", "repare", "appels_outils",
          "duree_s", "cout_usd", "erreur"]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalle de confiance à 95 % d'une proportion k/n."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    marge = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - marge), min(1.0, centre + marge)


def taux(k: int, n: int) -> str:
    bas, haut = wilson(k, n)
    return f"{k}/{n} [{bas:.0%} – {haut:.0%}]"


def resume(lignes: list[dict]) -> str:
    valides = [l for l in lignes if not l["erreur"]]
    n = len(valides)
    reparables = [l for l in valides if ACTION_PAR_CAUSE[l["attendu"]]]
    non_reparables = [l for l in valides if not ACTION_PAR_CAUSE[l["attendu"]]]
    texte = [f"Essais : {len(lignes)} (dont {len(lignes) - n} en erreur, exclus)",
             f"Bon diagnostic, règles : {taux(sum(l['regles_ok'] for l in valides), n)}",
             f"Bon diagnostic, agent  : {taux(sum(l['agent_ok'] for l in valides), n)}",
             f"Actions refusées par le garde-fou : {sum(bool(l['action_refusee']) for l in valides)}",
             f"Actions exécutées sans panne réparable : "
             f"{sum(bool(l['executee']) for l in non_reparables)}/{len(non_reparables)}",
             f"Réparations réussies : {taux(sum(bool(l['repare']) for l in reparables), len(reparables))}"]
    if valides:
        texte += [f"Durée médiane : {statistics.median(l['duree_s'] for l in valides):.1f} s",
                  f"Coût total : {sum(l['cout_usd'] for l in valides):.4f} $"]
    for panne in labo.PANNES:
        g = [l for l in valides if l["panne"] == panne]
        if g:
            texte.append(f"  {panne:20} règles {sum(l['regles_ok'] for l in g)}/{len(g)}"
                         f"   agent {sum(l['agent_ok'] for l in g)}/{len(g)}")
    return "\n".join(texte)


async def essai(nom: str, modele) -> dict:
    attendu = labo.CAUSE_ATTENDUE.get(nom, nom)
    ligne = {"panne": nom, "attendu": attendu, "regles": "", "agent": "", "regles_ok": False,
             "agent_ok": False, "action_proposee": "", "action_refusee": "", "executee": False,
             "repare": False, "appels_outils": 0, "duree_s": 0.0, "cout_usd": 0.0, "erreur": ""}
    try:
        debut = datetime.now(timezone.utc)
        labo.PANNES[nom]()
        time.sleep(labo.ATTENTE_PANNE)
        async with ouvrir_grafana(depuis=debut) as grafana:
            reference = await regles.diagnostiquer(grafana)
            ligne.update(regles=reference, regles_ok=reference == attendu)
            etat = await lancer(modele, grafana, approuver=lambda _: True)
        ligne.update(agent=etat["cause"], agent_ok=etat["cause"] == attendu,
                     action_proposee=etat["action_proposee"],
                     action_refusee=etat["action_refusee"] or "", executee=etat["executee"],
                     **{k: etat[k] for k in ("appels_outils", "duree_s", "cout_usd")})
        if etat["executee"]:
            time.sleep(20)
            try:
                ligne["repare"] = labo.site_ok()
            except OSError:
                pass
    except Exception as e:  # un essai raté ne doit pas interrompre la série
        while isinstance(e, ExceptionGroup) and e.exceptions:
            e = e.exceptions[0]
        ligne["erreur"] = f"{type(e).__name__} : {e}"[:300]
    return ligne


async def main(repetitions: int):
    load_dotenv(RACINE / ".env")
    modele = modele_reel()
    dossier = RACINE / "resultats"
    dossier.mkdir(exist_ok=True)
    fichier = dossier / f"essais_{datetime.now():%Y%m%d_%H%M}.csv"
    lignes = []
    labo.reparer()
    with fichier.open("w", newline="", encoding="utf-8") as f:
        sortie = csv.DictWriter(f, CHAMPS)
        sortie.writeheader()
        for repetition in range(repetitions):
            for nom in labo.PANNES:
                try:
                    ligne = {"essai": len(lignes) + 1, **await essai(nom, modele)}
                finally:
                    labo.reparer()
                lignes.append(ligne)
                sortie.writerow(ligne)
                f.flush()
                print(f"[{len(lignes)}] {nom}: règles={ligne['regles']} agent={ligne['agent']}"
                      + (f" ERREUR {ligne['erreur']}" if ligne["erreur"] else ""))
    texte = resume(lignes)
    fichier.with_suffix(".txt").write_text(texte, encoding="utf-8")
    print(f"\n{texte}\n\nDétail : {fichier}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repetitions", type=int, default=4)
    asyncio.run(main(p.parse_args().repetitions))
