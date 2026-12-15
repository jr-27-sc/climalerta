import json
import os
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
os.environ["DATA_DIR"] = str(RAIZ / "datos")
sys.path.insert(0, str(RAIZ / "src"))
import app  # noqa: E402


def llamar(ruta, metodo="GET", query=None, cuerpo=None):
    evento = {"rawPath": ruta, "requestContext": {"http": {"method": metodo}},
              "queryStringParameters": query, "body": json.dumps(cuerpo) if cuerpo is not None else None}
    r = app.handler(evento, None)
    return r["statusCode"], (json.loads(r["body"]) if r["headers"]["content-type"].startswith("application/json") else r["body"])


class PruebasClimAlerta(unittest.TestCase):
    def test_pagina(self):
        codigo, html = llamar("/")
        self.assertEqual(codigo, 200)
        self.assertIn("ClimAlerta", html)

    def test_zonas_demo_existen(self):
        codigo, zonas = llamar("/api/ubicaciones")
        self.assertEqual(codigo, 200)
        ids = {z["id"] for z in zonas}
        self.assertTrue({"lima", "piura", "cancun"} <= ids)
        for z in zonas:
            self.assertIn("lat", z)
            self.assertIn("lon", z)

    def test_cada_zona_muestra_algo_distinto(self):
        principales = {llamar("/api/riesgos", query={"id": i, "fecha": f})[1]["riesgo_principal"]
                       for i, f in [("lima", "2027-03-10"), ("piura", "2027-02-20"), ("cancun", "2027-09-15")]}
        self.assertEqual(principales, {"Dengue", "Inundaciones y desborde de ríos", "Huracanes"})

    def test_temporada_cambia_la_probabilidad(self):
        _, sep = llamar("/api/riesgos", query={"id": "cancun", "fecha": "2027-09-15"})
        _, ene = llamar("/api/riesgos", query={"id": "cancun", "fecha": "2027-01-15"})
        h_sep = next(r for r in sep["riesgos"] if r["tipo"] == "Huracanes")
        h_ene = next(r for r in ene["riesgos"] if r["tipo"] == "Huracanes")
        self.assertTrue(h_sep["en_temporada"])
        self.assertFalse(h_ene["en_temporada"])
        self.assertLess(h_ene["probabilidad"], h_sep["probabilidad"])
        self.assertIn("fuera de la temporada", ene["temporada"])

    def test_fecha_invalida_usa_hoy(self):
        codigo, z = llamar("/api/riesgos", query={"id": "lima", "fecha": "no-es-fecha"})
        self.assertEqual(codigo, 200)
        self.assertEqual(len(z["fecha"]), 10)

    def test_riesgos_ordenados(self):
        _, z = llamar("/api/riesgos", query={"id": "piura", "fecha": "2027-02-20"})
        probs = [r["probabilidad"] for r in z["riesgos"]]
        self.assertEqual(probs, sorted(probs, reverse=True))

    def test_plan_con_aviso_de_salud(self):
        codigo, p = llamar("/api/plan", "POST", cuerpo={"id": "lima", "fecha": "2027-03-10", "perfil": ["ninos", "x"]})
        self.assertEqual(codigo, 200)
        self.assertIn(app.AVISO_SALUD, p["texto"])
        self.assertIsNone(app.PROHIBIDAS.search(p["texto"]))

    def test_plan_agricultor(self):
        _, p = llamar("/api/plan", "POST", cuerpo={"id": "piura", "fecha": "2027-02-20", "perfil": ["agricultor"]})
        self.assertIn("canales y drenes", p["texto"])
        self.assertIn("seguro agrícola", p["texto"])
        _, sin = llamar("/api/plan", "POST", cuerpo={"id": "piura", "fecha": "2027-02-20", "perfil": []})
        self.assertNotIn("chacra", sin["texto"])

    def test_filtro_de_medicamentos(self):
        self.assertTrue(app.PROHIBIDAS.search("Puedes tomar paracetamol 500 mg"))
        self.assertTrue(app.PROHIBIDAS.search("Revisa la dosis"))
        self.assertIsNone(app.PROHIBIDAS.search("Acude a tu centro de salud y elimina el agua estancada"))

    def test_consejos_sin_medicamentos(self):
        datos = app.cargar_datos()
        for u in datos["ubicaciones"]:
            for r in u["riesgos"]:
                for c in r["consejos"]:
                    self.assertIsNone(app.PROHIBIDAS.search(c), c)

    def test_errores(self):
        self.assertEqual(llamar("/api/riesgos", query={"id": "marte"})[0], 404)
        self.assertEqual(llamar("/api/plan", "POST", cuerpo={"id": "marte"})[0], 404)
        self.assertEqual(llamar("/api/audio", "POST", cuerpo={})[0], 400)
        self.assertEqual(llamar("/nada")[0], 404)


if __name__ == "__main__":
    unittest.main()
