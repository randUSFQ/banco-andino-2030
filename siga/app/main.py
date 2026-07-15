"""SIGA — núcleo de captaciones de Banco Andino (1994, recreación docente).

Este servicio está DELIBERADAMENTE mal diseñado según los criterios del
Módulo 2. Cada defecto está marcado con `# DEFECTO(n)` y corresponde a un
hallazgo esperado del laboratorio L1 (autopsia del monolito):

  DEFECTO(1) Tabla maestra única CTAMAE: cliente, producto, saldo y estado
             conviven en la misma fila (en el SIGA real eran 312 columnas).
  DEFECTO(2) Transferencias SIN idempotencia: un reintento del canal
             debita dos veces. Hay un test que lo demuestra.
  DEFECTO(3) Cohesión técnica en el batch: el mismo recorrido que liquida
             intereses genera "de paso" el archivo para el buró de crédito.
  DEFECTO(4) El interés solo existe tras el cierre: el saldo intradía
             está incompleto por diseño.
  DEFECTO(5) Sin doble partida: los movimientos se aplican sobre el saldo
             sin asiento contable verificable.

NO corregir estos defectos: son el material de estudio. La modernización
consiste en extraer capacidades hacia el core, no en parchar SIGA.
"""
import os
from datetime import date, datetime, timezone

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import Boolean, Date, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./siga.db")
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class CTAMAE(Base):  # DEFECTO(1): la tabla maestra que lo sabe todo
    __tablename__ = "ctamae"
    cta: Mapped[int] = mapped_column(Integer, primary_key=True)
    ced_cliente: Mapped[str] = mapped_column(String)
    nom_cliente: Mapped[str] = mapped_column(String)
    cod_producto: Mapped[str] = mapped_column(String)
    tasa_bp: Mapped[int] = mapped_column(Integer)
    saldo: Mapped[int] = mapped_column(Integer)          # centavos
    int_acum: Mapped[int] = mapped_column(Integer, default=0)
    ult_liq: Mapped[date] = mapped_column(Date, default=date(2026, 1, 1))
    marca_buro: Mapped[bool] = mapped_column(Boolean, default=False)
    estado: Mapped[str] = mapped_column(String, default="A")


class MOVDIA(Base):
    __tablename__ = "movdia"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cta: Mapped[int] = mapped_column(Integer)
    tipo: Mapped[str] = mapped_column(String)  # D|C
    monto: Mapped[int] = mapped_column(Integer)
    glosa: Mapped[str] = mapped_column(String, default="")


app = FastAPI(title="SIGA · núcleo legado (1994)", version="31.7.2")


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


@app.get("/health")
def health():
    return {"servicio": "siga", "desde": 1994, "programas": 1847}


@app.get("/siga/cuentas/{cta}")
def get_cuenta(cta: int, s: Session = Depends(db)):
    c = s.get(CTAMAE, cta)
    if not c:
        raise HTTPException(404, "CTA NO EXISTE")
    return {"cta": c.cta, "cliente": c.nom_cliente, "cedula": c.ced_cliente,
            "producto": c.cod_producto, "saldo": c.saldo,
            "interes_pendiente_de_cierre": c.int_acum, "estado": c.estado}


@app.get("/siga/clientes/{cedula}")
def get_cliente(cedula: str, s: Session = Depends(db)):
    # DEFECTO(1): no hay maestro de clientes; se rasca la identidad de CTAMAE.
    filas = list(s.scalars(select(CTAMAE).where(CTAMAE.ced_cliente == cedula)))
    if not filas:
        raise HTTPException(404, "CLIENTE NO EXISTE")
    return {"cedula": cedula, "nombre": filas[0].nom_cliente,
            "cuentas": [f.cta for f in filas],
            "nota": "identidad derivada de CTAMAE; puede haber duplicados"}


class TransfIn(BaseModel):
    origen: int
    destino: int
    monto: int


@app.post("/siga/transferencias")
def transferir(body: TransfIn, s: Session = Depends(db)):
    """DEFECTO(2): sin clave de idempotencia. Si el canal reintenta porque
    no recibió respuesta, esta función debita dos veces con gusto."""
    o, d = s.get(CTAMAE, body.origen), s.get(CTAMAE, body.destino)
    if not o or not d:
        raise HTTPException(404, "CTA NO EXISTE")
    if o.estado != "A" or d.estado != "A":
        raise HTTPException(422, "CTA NO OPERATIVA")
    if o.saldo < body.monto:
        raise HTTPException(422, "SALDO INSUFICIENTE")
    o.saldo -= body.monto                       # DEFECTO(5): sin asiento
    d.saldo += body.monto
    s.add(MOVDIA(cta=o.cta, tipo="D", monto=body.monto, glosa="TRF"))
    s.add(MOVDIA(cta=d.cta, tipo="C", monto=body.monto, glosa="TRF"))
    return {"resultado": "OK", "advertencia": "operacion sin idempotencia (DEFECTO 2)"}


@app.post("/siga/batch/cierre")
def batch_cierre(s: Session = Depends(db)):
    """El cierre nocturno. DEFECTO(3): mientras liquida intereses, genera
    'de paso' el archivo del buró — dos responsabilidades, un recorrido."""
    hora = datetime.now(timezone.utc).hour
    advertencia = None
    if 10 <= hora <= 21:  # ventana simulada: el batch es cosa de la noche
        advertencia = "CIERRE EJECUTADO FUERA DE VENTANA (22:00-04:50). En 1994 esto tumbaba la agencia."

    liquidadas, buro_lineas = 0, []
    for c in s.scalars(select(CTAMAE).where(CTAMAE.estado == "A")):
        interes_dia = c.saldo * c.tasa_bp // 10000 // 365   # DEFECTO(4)
        c.int_acum += interes_dia
        c.ult_liq = date.today()
        liquidadas += 1
        # DEFECTO(3): "ya que estamos recorriendo todas las cuentas..."
        if c.saldo < 0 or c.marca_buro:
            buro_lineas.append(f"{c.ced_cliente}|{c.cta}|{c.saldo}")

    ruta_buro = os.getenv("BURO_PATH", "/tmp/buro_diario.txt")
    with open(ruta_buro, "w") as f:
        f.write("\n".join(buro_lineas))

    return {"cuentas_liquidadas": liquidadas,
            "archivo_buro": ruta_buro, "registros_buro": len(buro_lineas),
            "advertencia": advertencia,
            "nota": "interes acumulado se capitaliza en el cierre de mes (paso 11 de 14)"}


def seed():
    Base.metadata.create_all(engine)
    s = SessionLocal()
    try:
        if s.get(CTAMAE, 100001):
            return
        s.add_all([
            CTAMAE(cta=100001, ced_cliente="1712345678", nom_cliente="MARIA CAIZA",
                   cod_producto="01", tasa_bp=250, saldo=150000),
            CTAMAE(cta=100002, ced_cliente="0923456789", nom_cliente="JOSE GUAMAN",
                   cod_producto="02", tasa_bp=400, saldo=82050),
            CTAMAE(cta=100003, ced_cliente="0501234567", nom_cliente="CARLOS TIPAN",
                   cod_producto="01", tasa_bp=250, saldo=-4500, marca_buro=True),
        ])
        s.commit()
    finally:
        s.close()


if os.getenv("SKIP_SEED") != "1":
    seed()
