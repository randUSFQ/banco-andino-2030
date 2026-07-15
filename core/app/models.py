"""Modelos del core componible.

Cada dominio es dueño de sus tablas. Están en un solo archivo por claridad
docente, pero la regla de propiedad es estricta: ningún dominio consulta
directamente la tabla de otro — siempre pasa por el servicio del dueño.

El dinero se representa en CENTAVOS (enteros). Nunca en punto flotante.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def now() -> datetime:
    return datetime.now(timezone.utc)


# ── Dominio: Party Reference Data Directory ─────────────────────────────
class Party(Base):
    __tablename__ = "party_parties"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    identificacion: Mapped[str] = mapped_column(String, unique=True)
    nombre: Mapped[str] = mapped_column(String)
    verificado: Mapped[bool] = mapped_column(Boolean, default=False)


# ── Dominio: Product Directory ──────────────────────────────────────────
class Product(Base):
    __tablename__ = "product_products"
    code: Mapped[str] = mapped_column(String, primary_key=True)
    nombre: Mapped[str] = mapped_column(String)
    tasa_anual_bp: Mapped[int] = mapped_column(Integer)  # puntos básicos
    activo: Mapped[bool] = mapped_column(Boolean, default=True)


# ── Dominio: Savings Account (control record: la cuenta) ────────────────
class Account(Base):
    __tablename__ = "savings_accounts"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    party_id: Mapped[str] = mapped_column(String)          # referencia, no FK cruzada
    product_code: Mapped[str] = mapped_column(String)      # referencia, no FK cruzada
    estado: Mapped[str] = mapped_column(String, default="activa")  # activa|bloqueada|cerrada
    saldo: Mapped[int] = mapped_column(Integer, default=0)  # centavos
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Movement(Base):
    __tablename__ = "savings_movements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[str] = mapped_column(String, ForeignKey("savings_accounts.id"))
    tipo: Mapped[str] = mapped_column(String)   # debito|credito
    monto: Mapped[int] = mapped_column(Integer)
    ref: Mapped[str] = mapped_column(String)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Reservation(Base):
    """Reserva de fondos con vigencia: el patrón que convierte una caída
    a mitad de camino en un no-evento (ver Módulo 2, teoría §5)."""
    __tablename__ = "savings_reservations"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    account_id: Mapped[str] = mapped_column(String, ForeignKey("savings_accounts.id"))
    monto: Mapped[int] = mapped_column(Integer)
    estado: Mapped[str] = mapped_column(String, default="activa")  # activa|confirmada|liberada|expirada
    expira: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ref: Mapped[str] = mapped_column(String)


# ── Dominio: Payment Order (control record: la orden) ───────────────────
class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    idem_key: Mapped[str] = mapped_column(String, unique=True, index=True)
    origen: Mapped[str] = mapped_column(String)
    destino: Mapped[str] = mapped_column(String)
    monto: Mapped[int] = mapped_column(Integer)
    estado: Mapped[str] = mapped_column(String, default="recibida")
    # recibida|liquidada|rechazada|compensada
    resultado: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ── Dominio: Financial Accounting (libro mayor, doble partida) ──────────
class Journal(Base):
    __tablename__ = "ledger_journals"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    ref: Mapped[str] = mapped_column(String, index=True)
    descripcion: Mapped[str] = mapped_column(String, default="")
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Entry(Base):
    __tablename__ = "ledger_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    journal_id: Mapped[str] = mapped_column(String, ForeignKey("ledger_journals.id"))
    cuenta: Mapped[str] = mapped_column(String)   # cuenta contable
    debe: Mapped[int] = mapped_column(Integer, default=0)
    haber: Mapped[int] = mapped_column(Integer, default=0)


# ── Transversal: outbox de eventos (gancho del Módulo 4: data products) ─
class Event(Base):
    __tablename__ = "events_outbox"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dominio: Mapped[str] = mapped_column(String)
    tipo: Mapped[str] = mapped_column(String)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


# ── Gancho del Módulo 7: consentimiento como entidad con ciclo de vida ──
class Consent(Base):
    __tablename__ = "open_consents"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    party_id: Mapped[str] = mapped_column(String)
    tercero: Mapped[str] = mapped_column(String)
    alcance: Mapped[str] = mapped_column(String)  # p.ej. "saldos:leer"
    vigente_hasta: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revocado: Mapped[bool] = mapped_column(Boolean, default=False)
