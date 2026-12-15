"""Prueba ClimAlerta en tu computadora, sin AWS.

    python3 scripts/servidor_local.py
y abre http://localhost:8000  (o http://localhost:8000/?demo=cancun para el modo demo).
Lee datos/riesgos.json; el plan usa los consejos base (no llama a Bedrock ni a Polly).
"""

import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RAIZ = Path(__file__).resolve().parent.parent
os.environ.setdefault("DATA_DIR", str(RAIZ / "datos"))
sys.path.insert(0, str(RAIZ / "src"))
import app  # noqa: E402


class Manejador(BaseHTTPRequestHandler):
    def _atender(self, metodo):
        u = urlparse(self.path)
        largo = int(self.headers.get("content-length") or 0)
        evento = {
            "rawPath": u.path,
            "requestContext": {"http": {"method": metodo}},
            "queryStringParameters": {k: v[0] for k, v in parse_qs(u.query).items()} or None,
            "body": self.rfile.read(largo).decode("utf-8") if largo else None,
        }
        r = app.handler(evento, None)
        cuerpo = r["body"].encode("utf-8")
        self.send_response(r["statusCode"])
        for k, v in r["headers"].items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        self._atender("GET")

    def do_POST(self):
        self._atender("POST")


if __name__ == "__main__":
    puerto = int(os.environ.get("PORT", "8000"))
    print(f"ClimAlerta en http://localhost:{puerto}  (Ctrl+C para salir)")
    HTTPServer(("127.0.0.1", puerto), Manejador).serve_forever()
