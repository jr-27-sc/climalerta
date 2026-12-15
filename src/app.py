"""ClimAlerta: copiloto de prevención ante El Niño, según dónde estás.

Función AWS Lambda detrás de Amazon API Gateway (HTTP API).

Rutas:
    GET  /                    -> la página web (index.html)
    GET  /api/ubicaciones     -> lista de zonas con coordenadas (el navegador elige la más cercana)
    GET  /api/riesgos?id=lima&fecha=2027-03-10
                              -> riesgos, probabilidad y consejos de esa zona y temporada (desde Amazon S3)
    POST /api/plan            -> plan familiar en palabras sencillas (Amazon Bedrock)
    POST /api/audio           -> el plan leído en voz alta (Amazon Polly)

Privacidad: la ubicación del usuario NUNCA llega al servidor. El navegador
calcula la zona más cercana y solo envía su identificador (por ejemplo "lima").

Variables de entorno:
    DATA_BUCKET  bucket de S3 con datos/riesgos.json
    MODEL_ID     modelo de Bedrock (si falla se prueban otros)
    DATA_DIR     solo para pruebas locales: lee riesgos.json de una carpeta
"""

import base64
import json
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent

# (región, modelo) que se prueban en orden. None = la región donde corre la Lambda.
# Las cuentas nuevas de AWS quedan en una sola región (por ejemplo us-east-2), pero
# pueden llamar a Bedrock en us-east-1, donde los modelos Nova funcionan sin perfiles
# entre regiones.
MODELOS_BEDROCK = [
    (None, "us.amazon.nova-2-lite-v1:0"),
    ("us-east-1", "amazon.nova-lite-v1:0"),
    ("us-east-1", "amazon.nova-micro-v1:0"),
    (None, "us.amazon.nova-lite-v1:0"),
    (None, "amazon.nova-lite-v1:0"),
]

PERFILES = {
    "ninos": "niños pequeños",
    "mayores": "adultos mayores",
    "embarazo": "una persona embarazada",
    "mascotas": "mascotas",
    "agricultor": "un pequeño agricultor que vive de su chacra",
}

# Caso de negocio: pequeño agricultor. Consejos según el tipo de riesgo (datos de prueba).
CONSEJOS_AGRO = [
    (("inundac", "lluvia", "huaico", "desliz", "carretera"),
     "En tu chacra: limpia canales y drenes antes de las lluvias, y sube semillas, abonos y herramientas a un lugar alto."),
    (("huracán", "huracanes", "marejada"),
     "En tu chacra: refuerza techos, invernaderos y corrales, y si hay aviso, adelanta la cosecha de lo que esté listo."),
    (("calor", "escasez"),
     "En tu chacra: riega temprano o al atardecer, guarda agua y protege del sol a tus animales."),
    (("helada",),
     "En tu chacra: protege los cultivos sensibles por la noche y da abrigo a tus animales."),
    (("dengue",),
     "En tu chacra: no dejes agua estancada en pozas, bebederos ni llantas, y usa ropa de manga larga al trabajar."),
]
CONSEJO_AGRO_FINAL = ("Pregunta en la agencia agraria de tu zona si tu cultivo puede tener un seguro agrícola "
                      "y anota tus pérdidas con fotos si ocurren.")


def consejos_agro(z: dict) -> list:
    tipos = " ".join(r["tipo"].lower() for r in z["riesgos"] if r["en_temporada"]) or \
        " ".join(r["tipo"].lower() for r in z["riesgos"])
    lista = [texto for claves, texto in CONSEJOS_AGRO if any(c in tipos for c in claves)]
    return lista[:3] + [CONSEJO_AGRO_FINAL]

AVISO_SALUD = (
    "Si alguien de tu familia tiene fiebre u otros síntomas, acude a tu centro de salud. "
    "No te automediques."
)

# Palabras que la IA nunca debe usar: si aparecen, se descarta su texto.
PROHIBIDAS = re.compile(
    r"paracetamol|acetaminof|ibuprofeno|aspirina|naproxeno|diclofenaco|antibi[oó]tico|"
    r"\bdosis\b|\d+\s?mg\b|tomar? (una )?pastilla",
    re.IGNORECASE,
)

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
MESES_LARGOS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                "septiembre", "octubre", "noviembre", "diciembre"]
FACTOR_FUERA_DE_TEMPORADA = 0.3  # fuera de temporada la probabilidad baja al 30 %

_cache = {"datos": None, "planes": {}}


# ---------------------------------------------------------------------------
# 1. Datos (Amazon S3, o una carpeta local en pruebas)
# ---------------------------------------------------------------------------
def cargar_datos() -> dict:
    if _cache["datos"] is None:
        carpeta = os.environ.get("DATA_DIR")
        if carpeta:
            texto = Path(carpeta, "riesgos.json").read_text(encoding="utf-8")
        else:
            import boto3

            obj = boto3.client("s3").get_object(Bucket=os.environ["DATA_BUCKET"], Key="datos/riesgos.json")
            texto = obj["Body"].read().decode("utf-8")
        _cache["datos"] = json.loads(texto)
    return _cache["datos"]


def nivel(probabilidad: int) -> str:
    if probabilidad >= 60:
        return "Alta"
    if probabilidad >= 35:
        return "Media"
    return "Baja"


def leer_fecha(texto) -> date:
    """Fecha pedida (AAAA-MM-DD). Si falta o no es válida, hoy en hora de Lima (UTC-5)."""
    try:
        f = date.fromisoformat(str(texto))
        if 2000 <= f.year <= 2100:
            return f
    except ValueError:
        pass
    return (datetime.now(timezone.utc) - timedelta(hours=5)).date()


def texto_temporada(meses: list) -> str:
    return f"{MESES[meses[0] - 1]}–{MESES[meses[-1] - 1]}" if len(meses) > 1 else MESES[meses[0] - 1]


def ajustar(r: dict, mes: int) -> dict:
    """Aplica la temporada: dentro de ella, la probabilidad completa; fuera, reducida."""
    en_temporada = mes in r["meses"]
    prob = r["probabilidad"] if en_temporada else max(5, round(r["probabilidad"] * FACTOR_FUERA_DE_TEMPORADA))
    return dict(r, probabilidad=prob, probabilidad_en_temporada=r["probabilidad"], nivel=nivel(prob),
                en_temporada=en_temporada, temporada=texto_temporada(r["meses"]))


def ubicaciones(datos: dict) -> list:
    return [
        {"id": u["id"], "nombre": u["nombre"], "pais": datos["paises"][u["pais"]]["nombre"],
         "lat": u["lat"], "lon": u["lon"]}
        for u in datos["ubicaciones"]
    ]


def riesgos(datos: dict, ubicacion_id: str, fecha=None):
    u = next((x for x in datos["ubicaciones"] if x["id"] == ubicacion_id), None)
    if u is None:
        return None
    f = leer_fecha(fecha)
    pais = datos["paises"][u["pais"]]
    lista = sorted((ajustar(r, f.month) for r in u["riesgos"]), key=lambda r: -r["probabilidad"])
    activos = [r for r in lista if r["en_temporada"]]
    if activos:
        temporada = f"En {MESES_LARGOS[f.month - 1]} estás en temporada de: " + ", ".join(r["tipo"].lower() for r in activos) + "."
    else:
        temporada = (f"En {MESES_LARGOS[f.month - 1]} estás fuera de la temporada de mayor riesgo. "
                     "Es un buen momento para prepararte con calma.")
    return {
        "id": u["id"],
        "nombre": u["nombre"],
        "pais": pais["nombre"],
        "evento": datos["evento"],
        "fecha": f.isoformat(),
        "mes": MESES_LARGOS[f.month - 1],
        "temporada": temporada,
        "resumen": u["resumen"],
        "riesgos": lista,
        "riesgo_principal": lista[0]["tipo"],
        "hay_riesgo_de_salud": any(r["categoria"] == "salud" for r in lista),
        "aviso_salud": AVISO_SALUD,
        "emergencias": pais["emergencias"],
        "fuentes_oficiales": pais["fuentes_oficiales"],
        "aviso": datos["aviso"] + " " + datos.get("nota_temporadas", ""),
    }


# ---------------------------------------------------------------------------
# 2. Plan familiar: Amazon Bedrock con respaldo sin IA
# ---------------------------------------------------------------------------
def plan_sin_ia(z: dict, perfil: list) -> str:
    lineas = [f"Plan para tu familia en {z['nombre']} ante {z['evento']} ({z['mes']}):"]
    for r in z["riesgos"][:2]:
        cuando = "ahora es temporada" if r["en_temporada"] else f"su temporada es {r['temporada']}, prepárate con tiempo"
        lineas.append(f"- {r['tipo']} (probabilidad {r['nivel'].lower()}, {cuando}): {r['consejos'][0]} {r['consejos'][1] if len(r['consejos']) > 1 else ''}".strip())
    cuidar = [PERFILES[p] for p in ("ninos", "mayores", "embarazo") if p in perfil]
    if cuidar:
        lineas.append(f"- Pon atención especial a {' y '.join(cuidar)}: que estén hidratados y protegidos del calor y los mosquitos.")
    if "mascotas" in perfil:
        lineas.append("- Incluye agua y comida para tus mascotas en la mochila de emergencia.")
    if "agricultor" in perfil:
        lineas += [f"- {c}" for c in consejos_agro(z)]
    if z["hay_riesgo_de_salud"]:
        lineas.append(f"- {AVISO_SALUD}")
    lineas.append(f"Para emergencias: {z['emergencias']}.")
    return "\n".join(lineas)


def _prompt(z: dict, perfil: list) -> str:
    familia = ", ".join(PERFILES[p] for p in perfil) or "una familia sin necesidades especiales"
    datos = [{k: r[k] for k in ("tipo", "nivel", "probabilidad", "en_temporada", "temporada", "por_que", "consejos")}
             for r in z["riesgos"]]
    return (
        "Eres un asistente de prevención para familias. Con SOLO la información de abajo, escribe un plan "
        f"corto para una familia que vive en {z['nombre']} ({z['pais']}) ante el {z['evento']}. "
        f"La fecha es {z['fecha']} ({z['mes']}). {z['temporada']} "
        f"La familia incluye: {familia}.\n"
        "Reglas obligatorias:\n"
        "1. Máximo 8 viñetas cortas que empiecen con '- ', en español sencillo, ordenadas por prioridad.\n"
        "2. Usa solo los riesgos y consejos dados; adapta los consejos a quienes viven en la casa.\n"
        "3. Presenta todo como sugerencia. No inventes cifras ni riesgos. Da prioridad a los riesgos en temporada; "
        "para los que están fuera de temporada, sugiere prepararse con tiempo.\n"
        "4. Nunca recomiendes medicamentos, dosis ni tratamientos. Si hay riesgos de salud, la última viñeta "
        f"debe decir exactamente: '{AVISO_SALUD}'\n"
        "5. No uses títulos ni saludos.\n\n"
        f"Riesgos: {json.dumps(datos, ensure_ascii=False)}"
        + (("\nEsta persona además es pequeño agricultor: incluye 2 o 3 viñetas para proteger su chacra, "
            "su cosecha y sus animales, usando solo estos consejos: "
            + json.dumps(consejos_agro(z), ensure_ascii=False)) if "agricultor" in perfil else "")
    )


def plan(z: dict, perfil: list) -> dict:
    clave = (z["id"], z["fecha"][:7], tuple(sorted(perfil)))
    if clave in _cache["planes"]:
        return _cache["planes"][clave]

    resultado = {"texto": plan_sin_ia(z, perfil), "fuente": "Consejos base (Bedrock no disponible)"}
    if not os.environ.get("DATA_DIR"):  # en pruebas locales no se llama a AWS
        import boto3
        from botocore.config import Config

        config = Config(connect_timeout=3, read_timeout=15, retries={"max_attempts": 1})
        clientes = {}
        intentos = []
        for par in [(None, os.environ.get("MODEL_ID"))] + MODELOS_BEDROCK:
            if par[1] and par not in intentos:
                intentos.append(par)
        inicio = time.monotonic()
        for region, modelo in intentos:
            if time.monotonic() - inicio > 20:
                break
            try:
                if region not in clientes:
                    clientes[region] = boto3.client("bedrock-runtime", region_name=region, config=config)
                bedrock = clientes[region]
                resp = bedrock.converse(
                    modelId=modelo,
                    messages=[{"role": "user", "content": [{"text": _prompt(z, perfil)}]}],
                    inferenceConfig={"maxTokens": 500, "temperature": 0.3},
                )
                texto = resp["output"]["message"]["content"][0]["text"].strip()
                if PROHIBIDAS.search(texto):
                    print(f"Texto de {modelo} descartado por el filtro de seguridad")
                    resultado["fuente"] = "Consejos base (el filtro de seguridad descartó el texto de la IA)"
                    break
                if z["hay_riesgo_de_salud"] and AVISO_SALUD not in texto:
                    texto += f"\n- {AVISO_SALUD}"
                resultado = {"texto": texto, "fuente": f"Amazon Bedrock ({modelo})"}
                break
            except Exception as error:
                print(f"Bedrock no respondió con {modelo} ({region or 'región local'}): {error}")
    _cache["planes"][clave] = resultado
    return resultado


# ---------------------------------------------------------------------------
# 3. Audio: Amazon Polly
# ---------------------------------------------------------------------------
def audio(texto: str) -> dict:
    limpio = texto.replace("- ", "").strip()[:2900]
    if os.environ.get("DATA_DIR"):
        return {"audio": None, "fuente": "Sin AWS en pruebas locales"}
    import boto3

    polly = boto3.client("polly")
    for motor in ("neural", "standard"):
        try:
            resp = polly.synthesize_speech(
                Text=limpio, OutputFormat="mp3", VoiceId="Lupe", Engine=motor, LanguageCode="es-US"
            )
            mp3 = resp["AudioStream"].read()
            return {"audio": base64.b64encode(mp3).decode("ascii"), "fuente": f"Amazon Polly (voz Lupe, {motor})"}
        except Exception as error:
            print(f"Polly no respondió con el motor {motor}: {error}")
    return {"audio": None, "fuente": "Polly no disponible"}


# ---------------------------------------------------------------------------
# 4. Manejador de Lambda (evento de API Gateway HTTP API v2)
# ---------------------------------------------------------------------------
def _respuesta(codigo: int, cuerpo, tipo: str = "application/json; charset=utf-8") -> dict:
    if not isinstance(cuerpo, str):
        cuerpo = json.dumps(cuerpo, ensure_ascii=False)
    return {"statusCode": codigo, "headers": {"content-type": tipo, "cache-control": "no-store"}, "body": cuerpo}


def _cuerpo(event: dict) -> dict:
    texto = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        texto = base64.b64decode(texto).decode("utf-8")
    try:
        datos = json.loads(texto)
        return datos if isinstance(datos, dict) else {}
    except json.JSONDecodeError:
        return {}


def handler(event, context):
    ruta = event.get("rawPath", "/")
    metodo = event.get("requestContext", {}).get("http", {}).get("method", "GET")

    if ruta == "/" and metodo == "GET":
        return _respuesta(200, (AQUI / "index.html").read_text(encoding="utf-8"), "text/html; charset=utf-8")

    if ruta == "/api/ubicaciones" and metodo == "GET":
        return _respuesta(200, ubicaciones(cargar_datos()))

    if ruta == "/api/riesgos" and metodo == "GET":
        q = event.get("queryStringParameters") or {}
        z = riesgos(cargar_datos(), q.get("id", ""), q.get("fecha"))
        return _respuesta(200, z) if z else _respuesta(404, {"error": "Zona no encontrada"})

    if ruta == "/api/plan" and metodo == "POST":
        b = _cuerpo(event)
        z = riesgos(cargar_datos(), str(b.get("id", "")), b.get("fecha"))
        if not z:
            return _respuesta(404, {"error": "Zona no encontrada"})
        perfil = [p for p in b.get("perfil", []) if p in PERFILES] if isinstance(b.get("perfil"), list) else []
        return _respuesta(200, plan(z, perfil))

    if ruta == "/api/audio" and metodo == "POST":
        texto = str(_cuerpo(event).get("texto", "")).strip()
        if not texto:
            return _respuesta(400, {"error": "Falta el texto"})
        return _respuesta(200, audio(texto))

    return _respuesta(404, {"error": "Ruta no encontrada"})
