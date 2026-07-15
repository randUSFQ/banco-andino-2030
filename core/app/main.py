"""Core componible de Banco Andino.

El mismo binario sirve un dominio o todos: la variable DOMAINS decide qué
routers se montan. Así, el compose puede pasar de un despliegue monolítico
(ola 0) a un contenedor por dominio (olas siguientes) sin tocar el código:
solo se cambia la topología. Eso ES la componibilidad del Módulo 2.

  DOMAINS=party,product,savings,payment,ledger,open   (defecto: todos)
  CHAOS_DOMAIN=savings   → ese dominio responde 503 (ejercicio Módulo 6)
"""
import os
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import services as svc
from .db import Base, SessionLocal, engine
from .models import Account, Consent, Entry, Event, Journal, Movement, Party, Product

DOMAINS = [d.strip() for d in os.getenv(
    "DOMAINS", "party,product,savings,payment,ledger,open").split(",")]
CHAOS = os.getenv("CHAOS_DOMAIN", "")

app = FastAPI(title="Banco Andino · Core componible", version="1.0")


def db():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


@app.middleware("http")
async def chaos(request: Request, call_next):
    """Módulo 6: simular la caída de un dominio y medir la degradación."""
    if CHAOS and request.url.path.startswith(f"/{CHAOS}"):
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content={
            "error": "chaos", "detalle": f"Dominio {CHAOS} caído por inyección de fallo"})
    return await call_next(request)


@app.exception_handler(svc.DomainError)
async def domain_error(_, exc: svc.DomainError):
    from fastapi.responses import JSONResponse
    return JSONResponse(status_code=422, content={"error": exc.code, "detalle": exc.msg})


@app.get("/health")
def health():
    return {"servicio": "core", "dominios": DOMAINS, "chaos": CHAOS or None}


# ─── party ───────────────────────────────────────────────────────────
if "party" in DOMAINS:
    @app.get("/party/clientes/{party_id}", tags=["party"])
    def get_cliente(party_id: str, s: Session = Depends(db)):
        p = svc.party_get(s, party_id)
        return {"id": p.id, "identificacion": p.identificacion,
                "nombre": p.nombre, "verificado": p.verificado}

# ─── product ─────────────────────────────────────────────────────────
if "product" in DOMAINS:
    @app.get("/product/productos", tags=["product"])
    def list_productos(s: Session = Depends(db)):
        return [{"code": p.code, "nombre": p.nombre, "tasa_anual_bp": p.tasa_anual_bp}
                for p in s.scalars(select(Product).where(Product.activo))]

# ─── savings ─────────────────────────────────────────────────────────
if "savings" in DOMAINS:
    class AperturaIn(BaseModel):
        party_id: str
        product_code: str

    @app.get("/savings/cuentas/{account_id}", tags=["savings"])
    def get_cuenta(account_id: str, s: Session = Depends(db)):
        a = svc.savings_get(s, account_id)
        return {"id": a.id, "party_id": a.party_id, "producto": a.product_code,
                "estado": a.estado, "saldo": a.saldo,
                "disponible": svc.savings_available(s, account_id)}

    @app.get("/savings/cuentas/{account_id}/movimientos", tags=["savings"])
    def get_movs(account_id: str, s: Session = Depends(db)):
        svc.savings_get(s, account_id)
        return [{"tipo": m.tipo, "monto": m.monto, "ref": m.ref, "ts": str(m.ts)}
                for m in s.scalars(select(Movement).where(
                    Movement.account_id == account_id).order_by(Movement.id.desc()))]

    @app.post("/savings/cuentas", tags=["savings"], status_code=201)
    def abrir_cuenta(body: AperturaIn, s: Session = Depends(db)):
        svc.party_get(s, body.party_id)          # la identidad debe existir…
        svc.product_get(s, body.product_code)    # …y el producto también
        a = svc.savings_open(s, body.party_id, body.product_code)
        return {"id": a.id, "estado": a.estado}

# ─── payment ─────────────────────────────────────────────────────────
if "payment" in DOMAINS:
    class PagoIn(BaseModel):
        origen: str
        destino: str
        monto: int  # centavos

    @app.post("/payment/pagos", tags=["payment"])
    def crear_pago(body: PagoIn, s: Session = Depends(db),
                   idempotency_key: str = Header(..., alias="Idempotency-Key")):
        # POLICY-GATE:idempotencia — el chequeo de políticas del CI verifica
        # que este endpoint exija la cabecera. No retirar el marcador.
        return svc.payment_execute(s, idempotency_key, body.origen, body.destino, body.monto)

# ─── ledger ──────────────────────────────────────────────────────────
if "ledger" in DOMAINS:
    @app.get("/ledger/asientos", tags=["ledger"])
    def get_asientos(s: Session = Depends(db)):
        out = []
        for j in s.scalars(select(Journal).order_by(Journal.ts.desc()).limit(50)):
            out.append({"id": j.id, "ref": j.ref, "descripcion": j.descripcion,
                        "ts": str(j.ts),
                        "lineas": [{"cuenta": e.cuenta, "debe": e.debe, "haber": e.haber}
                                   for e in s.scalars(select(Entry).where(
                                       Entry.journal_id == j.id))]})
        return out

    @app.get("/ledger/eventos", tags=["ledger"])
    def get_eventos(s: Session = Depends(db)):
        """Outbox: la materia prima de los productos de dato del Módulo 4."""
        return [{"dominio": e.dominio, "tipo": e.tipo, "payload": e.payload, "ts": str(e.ts)}
                for e in s.scalars(select(Event).order_by(Event.id.desc()).limit(100))]

# ─── open finance (gancho Módulo 7) ──────────────────────────────────
if "open" in DOMAINS:
    @app.get("/open/saldos/{account_id}", tags=["open"])
    def open_saldo(account_id: str, s: Session = Depends(db),
                   consent_id: str = Header(..., alias="X-Consent-Id")):
        c = svc.consent_check(s, consent_id, "saldos:leer")
        a = svc.savings_get(s, account_id)
        if a.party_id != c.party_id:
            raise HTTPException(403, "El consentimiento no pertenece al titular de la cuenta")
        return {"cuenta": a.id, "saldo": a.saldo, "tercero": c.tercero}

    @app.post("/open/consentimientos/{consent_id}/revocar", tags=["open"])
    def revocar(consent_id: str, s: Session = Depends(db)):
        c = s.get(Consent, consent_id)
        if not c:
            raise HTTPException(404, "Consentimiento no existe")
        c.revocado = True
        svc.emit(s, "open", "consentimiento_revocado", {"id": c.id})
        return {"id": c.id, "revocado": True}


# ─── seed ────────────────────────────────────────────────────────────
def seed():
    Base.metadata.create_all(engine)
    s = SessionLocal()
    try:
        if s.scalar(select(Party).limit(1)):
            return
        s.add_all([
            Party(id="P-0001", identificacion="1712345678", nombre="María Caiza", verificado=True),
            Party(id="P-0002", identificacion="0923456789", nombre="José Guamán", verificado=True),
            Party(id="P-0003", identificacion="1104567890", nombre="Lucía Ortiz", verificado=True),
            Product(code="AHO-CLASICA", nombre="Ahorro Clásica", tasa_anual_bp=250),
            Product(code="AHO-PLUS", nombre="Ahorro Plus", tasa_anual_bp=400),
            Account(id="CA-1001", party_id="P-0001", product_code="AHO-CLASICA", saldo=150000),
            Account(id="CA-1002", party_id="P-0002", product_code="AHO-PLUS", saldo=82050),
            Account(id="CA-2001", party_id="P-0003", product_code="AHO-CLASICA",
                    saldo=30000, estado="bloqueada"),  # para provocar la compensación
            Consent(id="CON-DEMO1", party_id="P-0001", tercero="agregador-demo",
                    alcance="saldos:leer",
                    vigente_hasta=datetime.now(timezone.utc) + timedelta(days=90)),
        ])
        s.commit()
    finally:
        s.close()


if os.getenv("SKIP_SEED") != "1":
    seed()
