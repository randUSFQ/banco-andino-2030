"""Gateway strangler de Banco Andino.

Este es el punto donde el Módulo 2 (L5) se vuelve físico: el archivo
`waves.yml` declara, capacidad por capacidad, si el tráfico va a SIGA o
al core nuevo. Migrar una capacidad = editar una línea + pasar el CI
(el chequeo de políticas valida las dependencias entre olas) + desplegar.

Revertir una ola = volver a poner "siga" en esa línea. El laboratorio L5
pregunta: ¿y qué pasa con los datos escritos en el core durante la ventana?
Este gateway NO resuelve eso — a propósito. Es la discusión del módulo.

La ACL (capa anticorrupción) vive aquí: traduce identificadores de cuenta
del mundo SIGA (numéricos) al mundo core (CA-xxxx) durante la coexistencia.
"""
import os
from pathlib import Path

import httpx
import yaml
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

CORE = os.getenv("CORE_URL", "http://core:8000")
SIGA = os.getenv("SIGA_URL", "http://siga:8001")
WAVES_FILE = Path(os.getenv("WAVES_FILE", Path(__file__).parent.parent / "waves.yml"))

# Capacidad → (ruta en SIGA, ruta en core)
PATHS = {
    "clientes":     {"siga": f"{SIGA}/siga/clientes",     "core": f"{CORE}/party/clientes"},
    "productos":    {"siga": None,                         "core": f"{CORE}/product/productos"},
    "cuentas":      {"siga": f"{SIGA}/siga/cuentas",       "core": f"{CORE}/savings/cuentas"},
    "pagos":        {"siga": f"{SIGA}/siga/transferencias","core": f"{CORE}/payment/pagos"},
    "contabilidad": {"siga": None,                         "core": f"{CORE}/ledger/asientos"},
}

# ACL: mapa de coexistencia cuenta SIGA ↔ cuenta core (en producción, tabla).
ACL_CUENTAS = {"100001": "CA-1001", "100002": "CA-1002"}



app = FastAPI(title="Banco Andino · Gateway strangler")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
    ],
    allow_origin_regex=r"https://.*-3000\.app\.github\.dev",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def waves() -> dict:
    return yaml.safe_load(WAVES_FILE.read_text())


@app.get("/api/waves")
def get_waves():
    """El frontend pinta el plan de olas desde aquí: el plan ES el archivo."""
    return waves()


@app.get("/health")
def health():
    return {"servicio": "gateway", "rutas": waves()["rutas"]}


async def proxy(method: str, url: str, request: Request) -> Response:
    async with httpx.AsyncClient(timeout=10) as c:
        body = await request.body()
        headers = {k: v for k, v in request.headers.items()
                   if k.lower() in ("idempotency-key", "x-consent-id", "content-type")}
        r = await c.request(method, url, content=body, headers=headers)
        return Response(content=r.content, status_code=r.status_code,
                        media_type=r.headers.get("content-type"))


def target(capacidad: str) -> str | None:
    destino = waves()["rutas"].get(capacidad, "siga")
    return PATHS[capacidad][destino]


@app.get("/api/clientes/{ident}")
async def clientes(ident: str, request: Request):
    return await proxy("GET", f"{target('clientes')}/{ident}", request)


@app.get("/api/productos")
async def productos(request: Request):
    base = target("productos")
    if base is None:
        return JSONResponse(status_code=501, content={
            "error": "sin_capacidad",
            "detalle": "SIGA no expone catálogo de productos: el producto vive "
                       "hardcodeado en 1 847 programas. Hallazgo del laboratorio L1."})
    return await proxy("GET", base, request)


@app.get("/api/cuentas/{cta}")
async def cuentas(cta: str, request: Request):
    return await proxy("GET", f"{target('cuentas')}/{cta}", request)


@app.post("/api/pagos")
async def pagos(request: Request):
    destino = waves()["rutas"].get("pagos", "siga")
    body = await request.json()
    if destino == "core":
        # ACL: si el canal manda cuentas del mundo SIGA, se traducen aquí.
        for campo in ("origen", "destino"):
            v = str(body.get(campo, ""))
            if v in ACL_CUENTAS:
                body[campo] = ACL_CUENTAS[v]
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(f"{CORE}/payment/pagos", json=body, headers={
                "Idempotency-Key": request.headers.get("Idempotency-Key", "")})
            return JSONResponse(status_code=r.status_code, content=r.json())
    # Mundo SIGA: nótese que la Idempotency-Key del canal SE PIERDE aquí.
    # SIGA no la entiende. Ese es el DEFECTO(2) visto desde el gateway.
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(f"{SIGA}/siga/transferencias", json={
            "origen": int(body["origen"]), "destino": int(body["destino"]),
            "monto": int(body["monto"])})
        return JSONResponse(status_code=r.status_code, content=r.json())


@app.get("/api/contabilidad")
async def contabilidad(request: Request):
    base = target("contabilidad")
    if base is None:
        return JSONResponse(status_code=501, content={
            "error": "sin_capacidad",
            "detalle": "SIGA no tiene libro de doble partida (DEFECTO 5). "
                       "La contabilidad verificable llega con la última ola."})
    return await proxy("GET", base, request)


@app.post("/api/siga/batch")
async def siga_batch(request: Request):
    """Passthrough docente al cierre nocturno (laboratorio L1)."""
    return await proxy("POST", f"{SIGA}/siga/batch/cierre", request)


@app.get("/api/eventos")
async def eventos(request: Request):
    return await proxy("GET", f"{CORE}/ledger/eventos", request)
