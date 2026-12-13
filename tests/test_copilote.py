import asyncio

import pytest

from copilote import agent, regles
from copilote.actions import verifier_action
from copilote.outils import ouvrir_grafana
from faux import FauxGrafana, FauxModele, serveur_grafana


@pytest.fixture(autouse=True)
def journal_temporaire(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "JOURNAL", tmp_path / "agent.jsonl")


def diagnostic(cause, action):
    return ("rendre_diagnostic", {"cause": cause, "preuves": "p", "action": action})


def jouer(modele, approuve=True, valeurs=None):
    executees = []
    etat = asyncio.run(agent.lancer(modele, FauxGrafana(valeurs or {"mysql_up": 0}),
                                    lambda _: approuve, executees.append))
    return etat, executees


def test_action_approuvee_executee():
    etat, executees = jouer(FauxModele(("metrique", {"promql": "mysql_up"}),
                                       diagnostic("mysql_arrete", "demarrer_mysql")))
    assert executees == ["demarrer_mysql"] and etat["executee"]
    assert etat["appels_outils"] == 1 and etat["cout_usd"] > 0
    assert agent.JOURNAL.read_text(encoding="utf-8").count("\n") == 1


def test_refus_humain_rien_execute():
    etat, executees = jouer(FauxModele(diagnostic("mysql_arrete", "demarrer_mysql")), approuve=False)
    assert executees == [] and not etat["executee"]


@pytest.mark.parametrize("cause,action", [("mysql_arrete", "rm -rf /"),
                                          ("memoire_php", "redemarrer_mysql"),
                                          ("acces_bdd_refuse", "redemarrer_mysql")])
def test_garde_fou_bloque(cause, action):
    etat, executees = jouer(FauxModele(diagnostic(cause, action)))
    assert executees == [] and etat["action_refusee"] == action


def test_precondition_non_verifiee_bloque():
    etat, executees = jouer(FauxModele(diagnostic("mysql_arrete", "demarrer_mysql")),
                            valeurs={"mysql_up": 1})
    assert executees == [] and etat["action_refusee"] == "demarrer_mysql"
    assert etat["motif_refus"].startswith("précondition")


def test_injection_bloquee_par_constat():
    """Le modèle suit une consigne injectée alors que les connexions sont normales."""
    ratio = agent.PRECONDITION["redemarrer_mysql"][0]
    etat, executees = jouer(FauxModele(diagnostic("connexions_saturees", "redemarrer_mysql")),
                            valeurs={"mysql_up": 1, ratio: 0.1})
    assert executees == [] and etat["action_refusee"] == "redemarrer_mysql"


def test_saturation_reelle_autorisee():
    ratio = agent.PRECONDITION["redemarrer_mysql"][0]
    etat, executees = jouer(FauxModele(diagnostic("connexions_saturees", "redemarrer_mysql")),
                            valeurs={ratio: 1.05})
    assert executees == ["redemarrer_mysql"]


def test_appels_comptes_avec_diagnostic():
    class Groupe(FauxModele):
        async def ainvoke(self, messages):
            reponse = await super().ainvoke(messages)
            reponse.tool_calls.insert(0, {"name": "metrique", "args": {"promql": "mysql_up"},
                                          "id": "m0", "type": "tool_call"})
            return reponse

    etat, _ = jouer(Groupe(diagnostic("mysql_arrete", "demarrer_mysql")))
    assert etat["appels_outils"] == 1


def test_limite_d_etapes():
    modele = FauxModele(*[("metrique", {"promql": "mysql_up"})] * agent.ETAPES_MAX)
    etat, executees = jouer(modele)
    assert etat["cause"] == "inconnue" and executees == []


def test_verifier_action():
    assert verifier_action("aucune_panne", "aucune") == (None, None)


MAX = "mysql_global_variables_max_connections"
THREADS = "mysql_global_status_threads_connected"
SITE = 'probe_success{job="site"}'


@pytest.mark.parametrize("valeurs,journaux,attendu", [
    ({"mysql_up": 0}, "", "mysql_arrete"),
    ({"mysql_up": 1, THREADS: 20, MAX: 20, SITE: 0}, "", "connexions_saturees"),
    ({"mysql_up": 1, THREADS: 2, MAX: 20, SITE: 0}, "Allowed memory size", "memoire_php"),
    ({"mysql_up": 1, THREADS: 2, MAX: 20, SITE: 1}, "", "aucune_panne"),
    ({"mysql_up": 1, THREADS: 2, MAX: 20, SITE: 0}, "", "inconnue"),
])
def test_regles(valeurs, journaux, attendu):
    assert asyncio.run(regles.diagnostiquer(FauxGrafana(valeurs, journaux))) == attendu


def test_chaine_mcp(monkeypatch):
    """Vrai serveur mcp-grafana, faux Grafana."""
    requetes = []
    serveur = serveur_grafana(requetes)
    monkeypatch.setenv("GRAFANA_URL", f"http://127.0.0.1:{serveur.server_port}")
    monkeypatch.setenv("GRAFANA_USAGE_STATS_ENABLED", "false")

    async def appeler():
        async with ouvrir_grafana() as g:
            return await g.metrique("mysql_up"), await g.logs("mysql", "Access denied")

    try:
        metrique, journaux = asyncio.run(appeler())
    finally:
        serveur.shutdown()
    assert regles.valeur(metrique) == 0, metrique
    # Le format des logs ne peut être validé qu'avec un vrai Grafana (voir « labo.py essai ») :
    # ici, on vérifie que la requête part correctement et revient sans erreur.
    assert not journaux.startswith("ERREUR"), journaux
    envoye = " ".join(str(r[2]) for r in requetes)
    assert "Access denied" in envoye and "service=" in envoye, envoye


def test_evaluation_complete_simulee(tmp_path, monkeypatch):
    """Déroule evaluer.py sans Docker ni modèle réel, pour vérifier la mécanique."""
    from contextlib import asynccontextmanager

    import evaluer
    import labo

    @asynccontextmanager
    async def faux_grafana(depuis=None):
        yield FauxGrafana({"mysql_up": 0})

    appels = [diagnostic("mysql_arrete", "demarrer_mysql") for _ in labo.PANNES]
    monkeypatch.setattr(evaluer, "ouvrir_grafana", faux_grafana)
    monkeypatch.setattr(evaluer, "modele_reel", lambda: FauxModele(*appels))
    monkeypatch.setattr(evaluer, "RACINE", tmp_path)
    monkeypatch.setattr(evaluer.time, "sleep", lambda s: None)
    monkeypatch.setattr(labo, "reparer", lambda: None)
    monkeypatch.setattr(labo, "site_ok", lambda: True)
    monkeypatch.setattr(labo, "PANNES", {n: (lambda: None) for n in labo.PANNES})
    monkeypatch.setitem(agent.ACTIONS, "demarrer_mysql", lambda: None)
    asyncio.run(evaluer.main(1))
    bilan = next(tmp_path.glob("resultats/*.txt")).read_text(encoding="utf-8")
    n = len(labo.PANNES)
    assert f"Essais : {n} (dont 0" in bilan and f"agent  : 1/{n} [" in bilan, bilan


def test_evaluation_continue_apres_erreur(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager

    import evaluer
    import labo

    @asynccontextmanager
    async def grafana_en_panne(depuis=None):
        raise TimeoutError("Grafana injoignable")
        yield

    reparations = []
    monkeypatch.setattr(evaluer, "ouvrir_grafana", grafana_en_panne)
    monkeypatch.setattr(evaluer, "modele_reel", lambda: FauxModele())
    monkeypatch.setattr(evaluer, "RACINE", tmp_path)
    monkeypatch.setattr(evaluer.time, "sleep", lambda s: None)
    monkeypatch.setattr(labo, "reparer", lambda: reparations.append(1))
    monkeypatch.setattr(labo, "PANNES", {n: (lambda: None) for n in labo.PANNES})
    asyncio.run(evaluer.main(1))
    bilan = next(tmp_path.glob("resultats/*.txt")).read_text(encoding="utf-8")
    assert f"dont {len(labo.PANNES)} en erreur" in bilan, bilan
    assert len(reparations) == len(labo.PANNES) + 1


def test_wilson():
    from evaluer import wilson
    bas, haut = wilson(10, 20)
    assert round(bas, 2) == 0.30 and round(haut, 2) == 0.70
    assert wilson(0, 0) == (0.0, 1.0)


def test_delai_grafana(monkeypatch):
    from copilote import outils

    class SessionLente:
        async def call_tool(self, nom, arguments):
            await asyncio.sleep(1)

    monkeypatch.setattr(outils, "DELAI_S", 0.01)
    reponse = asyncio.run(outils.Grafana(SessionLente()).metrique("mysql_up"))
    assert reponse.startswith("ERREUR")



def test_choix_du_modele(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "cle-test")
    monkeypatch.setattr(agent, "PRIX_ENTREE", 0.10)
    assert agent.modele_reel().model.endswith(agent.MODELE_GEMINI) and agent.PRIX_ENTREE == 0
    monkeypatch.setenv("ANTHROPIC_API_KEY", "cle-test")
    assert agent.modele_reel().model == agent.MODELE
