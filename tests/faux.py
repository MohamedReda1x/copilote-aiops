"""Doublures pour tester sans token : faux modèle et faux serveur Grafana."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from langchain_core.messages import AIMessage


class FauxModele:
    def __init__(self, *etapes):
        self.etapes = list(etapes)
        self.recus = []

    def bind_tools(self, outils):
        return self

    async def ainvoke(self, messages):
        self.recus = list(messages)
        nom, args = self.etapes.pop(0)
        return AIMessage("", tool_calls=[{"name": nom, "args": args, "id": f"a{len(self.etapes)}"}],
                         usage_metadata={"input_tokens": 1000, "output_tokens": 100,
                                         "total_tokens": 1100})


class FauxGrafana:
    def __init__(self, valeurs, journaux=""):
        self.valeurs, self.journaux = valeurs, journaux

    async def metrique(self, promql):
        if promql not in self.valeurs:
            return "[]"
        return json.dumps({"data": [{"metric": {}, "value": [0, str(self.valeurs[promql])]}]})

    async def logs(self, service, filtre=""):
        return self.journaux


def trame_prometheus():
    return {"schema": {"refId": "A", "meta": {"type": "numeric-multi"}, "fields": [
        {"name": "Time", "type": "time", "typeInfo": {"frame": "time.Time"}},
        {"name": "Value", "type": "number", "typeInfo": {"frame": "float64"}, "labels": {"__name__": "mysql_up"}}]},
        "data": {"values": [[1700000000000], [0]]}}


def trame_loki():
    return {"schema": {"refId": "A", "fields": [
        {"name": "labels", "type": "other", "typeInfo": {"frame": "json.RawMessage"}}, {"name": "Time", "type": "time", "typeInfo": {"frame": "time.Time"}},
        {"name": "Line", "type": "string", "typeInfo": {"frame": "string"}}, {"name": "tsNs", "type": "string", "typeInfo": {"frame": "string"}}]},
        "data": {"values": [[{"service": "mysql"}], [1700000000000],
                            ["Access denied for user"], ["1700000000000000000"]]}}


def serveur_grafana(requetes: list):
    """Imite les routes Grafana utilisées par mcp-grafana et note les requêtes reçues."""
    class Gestionnaire(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def repondre(self):
            url = urlparse(self.path)
            corps = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            requetes.append((self.command, url.path, parse_qs(url.query) | parse_qs(corps)))
            if "/datasources/uid/" in url.path and "/resources" not in url.path and "/proxy" not in url.path:
                uid = url.path.rstrip("/").split("/")[-1]
                donnees = {"id": 1, "uid": uid, "name": uid, "type": uid, "access": "proxy",
                           "url": "http://x", "jsonData": {}}
            elif url.path == "/api/ds/query":
                donnees = {"results": {"A": {"status": 200, "frames": [
                    trame_loki() if '"loki"' in corps else trame_prometheus()]}}}
            else:
                donnees = {}
            charge = json.dumps(donnees).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(charge)))
            self.end_headers()
            self.wfile.write(charge)

        do_GET = do_POST = repondre

    serveur = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur
