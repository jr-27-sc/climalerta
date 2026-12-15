# ClimAlerta 🌦️

**Tu copiloto de prevención ante El Niño, según dónde estás y la época del año.**

Proyecto para el **Hackathon AWS desde Cero 2026** (Código Facilito) · Reto: **Impacto social**

Autor: **Junior Huamani**

- **Demo en línea:** https://5qxerq1nvc.execute-api.us-east-2.amazonaws.com/
- **Modo demo (para probar otros lugares):** agrega `?demo=lima`, `?demo=piura` o `?demo=cancun` al final de la URL, o usa el enlace "Modo demo" al pie de la página.

![Arquitectura](docs/arquitectura.png)

## El problema

Cuando llega El Niño, las familias reciben avisos generales que no dicen **qué hacer en su casa, en su ciudad y en esta época**. En Lima preocupa el dengue; en Piura, las inundaciones; en Cancún, los huracanes. Y el mismo lugar no tiene el mismo riesgo en febrero que en septiembre. Si el consejo no es concreto, la familia no actúa a tiempo.

## La solución

ClimAlerta detecta dónde estás (con tu permiso) y la fecha de hoy, y te muestra:

1. **Tu riesgo principal** y los demás riesgos de tu zona, cada uno con su **probabilidad** (alta, media o baja).
2. **Si estás en temporada o no.** Fuera de temporada la probabilidad baja y la app te sugiere prepararte con calma.
3. **Consejos prácticos** de prevención para cada riesgo.
4. **Un plan familiar con IA** (Amazon Bedrock) que se adapta a quién vive en tu casa: niños, adultos mayores, embarazo o mascotas.
5. **Un caso de negocio: el pequeño agricultor.** Si marcas "Soy agricultor", el plan suma consejos para proteger tu chacra, tu cosecha y tus animales según los riesgos de tu zona.
6. **El plan en voz alta** (Amazon Polly), útil para personas que leen con dificultad.
7. **Números de emergencia y fuentes oficiales** de tu país para confirmar cada aviso.

Todo se presenta como **sugerencia**. En temas de salud la app solo da consejos generales de prevención y siempre dice: *"Si alguien de tu familia tiene fiebre u otros síntomas, acude a tu centro de salud. No te automediques."* Nunca recomienda medicamentos.

## Cómo usa AWS

| Servicio | Para qué |
|---|---|
| **Amazon API Gateway** (HTTP API) | URL pública, con límite de peticiones para evitar abusos |
| **AWS Lambda** (Python 3.12) | Sirve la página, calcula el riesgo por zona y temporada, llama a Bedrock y Polly |
| **Amazon S3** | Guarda los datos de riesgo por zona (bucket privado) |
| **Amazon Bedrock** (Amazon Nova) | Escribe el plan familiar en palabras sencillas |
| **Amazon Polly** (voz Lupe) | Lee el plan en voz alta |
| **AWS CloudFormation** | Crea todo con un solo archivo (`template.yaml`) |
| **IAM y CloudWatch** | Permisos mínimos y registros |

### IA responsable

- La IA solo puede usar los riesgos y consejos de la zona. No inventa cifras.
- Un **filtro de seguridad** revisa el texto de la IA: si menciona medicamentos o dosis, se descarta y se muestran los consejos base.
- Si Bedrock o Polly no responden, la app sigue funcionando con los consejos base y la voz del navegador.

### Privacidad

Tu ubicación exacta **nunca sale de tu navegador**. El navegador calcula cuál es la zona más cercana y solo envía su nombre (por ejemplo, `lima`). No se guarda nada sobre el usuario.

## Datos

Los datos están en `datos/riesgos.json`: 7 zonas de Perú, México y Estados Unidos (Lima, Piura, Cusco, Ciudad de México, Baja California Sur, Cancún y Los Ángeles).

> ⚠️ **Son datos de prueba.** Las probabilidades y los meses de temporada son ilustrativos y aproximados, no pronósticos oficiales. Para avisos reales consulta SENAMHI e INDECI (Perú), SMN y Protección Civil (México) o el National Weather Service (EE. UU.).

## Pruébalo en tu computadora (sin AWS)

```bash
python3 scripts/servidor_local.py
```

Abre http://localhost:8000 (o http://localhost:8000/?demo=cancun). En modo local el plan usa los consejos base.

Pruebas automáticas:

```bash
python3 -m unittest discover tests
```

## Publicarlo en AWS (5 minutos)

En **AWS CloudShell** (usa la región de tu consola, por ejemplo `us-east-2`), con esta carpeta subida:

```bash
bash desplegar.sh
```

Al final verás la URL de la demo.

## Costos

Con poco uso entra casi todo en la capa gratuita. Bedrock y Polly cobran por uso (centavos para una demo). Para borrar todo:

```bash
bash borrar.sh
```

## Estructura

```
src/app.py            Lambda: rutas, temporada, Bedrock, Polly
src/index.html        Página web (ubicación, modo demo, plan, audio)
datos/riesgos.json    Datos de prueba por zona
template.yaml         Infraestructura (CloudFormation + SAM)
desplegar.sh          Publica todo en AWS
borrar.sh             Borra todo
tests/                Pruebas automáticas
docs/                 Diagrama de arquitectura
```

## Licencia

MIT
