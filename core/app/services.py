"""Servicios de dominio del core componible.

Aquí vive la mecánica que el Módulo 2 enseña en el laboratorio L4:
  - idempotencia en la puerta (antes de cualquier efecto),
  - reserva con vigencia antes de cualquier apunte,
  - compensación contable (asiento contrario) en lugar de rollback.

Regla de oro: un servicio solo toca las tablas de su dominio.
El dominio de pagos NUNCA escribe savings_accounts: llama a savings_*.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    Account, Consent, Entry, Event, Journal, Movement, Party,
    PaymentOrder, Product, Reservation, now, uid,
)


class DomainError(Exception):
    def __init__(self, code: str, msg: str):
        self.code, self.msg = code, msg
        super().__init__(msg)


def emit(s: Session, dominio: str, tipo: str, payload: dict) -> None:
    """Outbox transaccional: el evento se confirma con la transacción.
    Módulo 4 construye sus productos de dato leyendo esta tabla."""
    s.add(Event(dominio=dominio, tipo=tipo, payload=payload))


# ═══ Party ═══════════════════════════════════════════════════════════
def party_get(s: Session, party_id: str) -> Party:
    p = s.get(Party, party_id)
    if not p:
        raise DomainError("party_no_existe", f"Cliente {party_id} no existe")
    return p


# ═══ Product ═════════════════════════════════════════════════════════
def product_get(s: Session, code: str) -> Product:
    p = s.get(Product, code)
    if not p or not p.activo:
        raise DomainError("producto_no_disponible", f"Producto {code} no disponible")
    return p


# ═══ Savings ═════════════════════════════════════════════════════════
def savings_get(s: Session, account_id: str) -> Account:
    a = s.get(Account, account_id)
    if not a:
        raise DomainError("cuenta_no_existe", f"Cuenta {account_id} no existe")
    return a


def savings_expire_reservations(s: Session, account_id: str) -> int:
    """Las reservas vencidas se expiran de forma perezosa: nadie tiene que
    'darse cuenta' de una caída para que el saldo disponible se restituya."""
    n = 0
    for r in s.scalars(select(Reservation).where(
            Reservation.account_id == account_id, Reservation.estado == "activa")):
        exp = r.expira if r.expira.tzinfo else r.expira.replace(tzinfo=timezone.utc)
        if exp <= datetime.now(timezone.utc):
            r.estado = "expirada"
            n += 1
    return n


def savings_available(s: Session, account_id: str) -> int:
    savings_expire_reservations(s, account_id)
    a = savings_get(s, account_id)
    reservado = sum(r.monto for r in s.scalars(select(Reservation).where(
        Reservation.account_id == account_id, Reservation.estado == "activa")))
    return a.saldo - reservado


def savings_open(s: Session, party_id: str, product_code: str) -> Account:
    a = Account(id=uid("CA"), party_id=party_id, product_code=product_code)
    s.add(a)
    emit(s, "savings", "cuenta_abierta", {"cuenta": a.id, "cliente": party_id})
    return a


def savings_reserve(s: Session, account_id: str, monto: int, ttl_s: int, ref: str) -> Reservation:
    a = savings_get(s, account_id)
    if a.estado != "activa":
        raise DomainError("cuenta_no_operativa", f"Cuenta {account_id} en estado {a.estado}")
    if savings_available(s, account_id) < monto:
        raise DomainError("fondos_insuficientes", "Saldo disponible insuficiente")
    r = Reservation(id=uid("RSV"), account_id=account_id, monto=monto,
                    expira=now() + timedelta(seconds=ttl_s), ref=ref)
    s.add(r)
    return r


def savings_confirm_reservation(s: Session, reservation_id: str) -> None:
    """Confirma la reserva y aplica el débito. Es el único camino al débito:
    no existe 'debitar sin reservar' en este core."""
    r = s.get(Reservation, reservation_id)
    if not r or r.estado != "activa":
        raise DomainError("reserva_invalida", "Reserva inexistente, vencida o ya usada")
    a = savings_get(s, r.account_id)
    a.saldo -= r.monto
    r.estado = "confirmada"
    s.add(Movement(account_id=a.id, tipo="debito", monto=r.monto, ref=r.ref))
    emit(s, "savings", "debito_aplicado", {"cuenta": a.id, "monto": r.monto, "ref": r.ref})


def savings_credit(s: Session, account_id: str, monto: int, ref: str) -> None:
    a = savings_get(s, account_id)
    if a.estado != "activa":
        raise DomainError("cuenta_no_operativa", f"Cuenta {account_id} en estado {a.estado}")
    a.saldo += monto
    s.add(Movement(account_id=a.id, tipo="credito", monto=monto, ref=ref))
    emit(s, "savings", "credito_aplicado", {"cuenta": a.id, "monto": monto, "ref": ref})


# ═══ Ledger (doble partida) ══════════════════════════════════════════
def ledger_post(s: Session, ref: str, descripcion: str, entries: list[tuple[str, int, int]]) -> Journal:
    """entries: [(cuenta_contable, debe, haber), ...]. Debe cuadrar o no entra."""
    if sum(e[1] for e in entries) != sum(e[2] for e in entries):
        raise DomainError("asiento_descuadrado", "El asiento no cuadra: debe != haber")
    j = Journal(id=uid("AS"), ref=ref, descripcion=descripcion)
    s.add(j)
    for cuenta, debe, haber in entries:
        s.add(Entry(journal_id=j.id, cuenta=cuenta, debe=debe, haber=haber))
    return j


# ═══ Payment: la saga de transferencia (laboratorio L4 en código) ════
CTA_DEPOSITOS = "2110-DEPOSITOS-VISTA"


def payment_execute(s: Session, idem_key: str, origen: str, destino: str, monto: int) -> dict:
    """Secuencia exacta del ejercicio interactivo de L4:
      1. idempotencia en la puerta        4. débito (confirmar reserva)
      2. validar y resolver cuentas       5. crédito (o compensación)
      3. reservar con vigencia            6. confirmar y registrar asiento
      7. (la notificación la hace el canal al recibir la respuesta)
    """
    if not idem_key or len(idem_key) < 8:
        raise DomainError("idem_key_requerida",
                          "Idempotency-Key es obligatoria (mínimo 8 caracteres)")

    # 1 ─ Puerta de idempotencia: si la clave existe, mismo resultado, cero efectos.
    prev = s.scalar(select(PaymentOrder).where(PaymentOrder.idem_key == idem_key))
    if prev:
        return {**prev.resultado, "orden": prev.id, "replayed": True}

    order = PaymentOrder(id=uid("PO"), idem_key=idem_key,
                         origen=origen, destino=destino, monto=monto)
    s.add(order)

    def close(estado: str, detalle: dict) -> dict:
        order.estado = estado
        order.resultado = {"estado": estado, "monto": monto,
                           "origen": origen, "destino": destino, **detalle}
        emit(s, "payment", f"orden_{estado}", {"orden": order.id, **order.resultado})
        return {**order.resultado, "orden": order.id, "replayed": False}

    # 2 ─ Validación (las cuentas SIGA llegan traducidas por la ACL del gateway).
    if monto <= 0:
        return close("rechazada", {"motivo": "monto_invalido"})
    try:
        savings_get(s, origen), savings_get(s, destino)
    except DomainError as e:
        return close("rechazada", {"motivo": e.code})

    # 3 ─ Reserva con vigencia: si el proceso muere aquí, la reserva expira sola.
    try:
        rsv = savings_reserve(s, origen, monto, ttl_s=120, ref=order.id)
    except DomainError as e:
        return close("rechazada", {"motivo": e.code})

    # 4 ─ Débito: única vía, confirmar la reserva.
    savings_confirm_reservation(s, rsv.id)

    # 5 ─ Crédito al destino. Si falla: COMPENSACIÓN, no rollback.
    try:
        savings_credit(s, destino, monto, ref=order.id)
    except DomainError as e:
        savings_credit(s, origen, monto, ref=f"{order.id}-COMP")
        ledger_post(s, f"{order.id}-COMP", "Reverso por compensación: crédito destino falló",
                    [(CTA_DEPOSITOS, 0, monto), (CTA_DEPOSITOS, monto, 0)])
        return close("compensada", {"motivo": e.code,
                                    "nota": "débito reversado con asiento contrario"})

    # 6 ─ Asiento de liquidación y cierre de la orden.
    ledger_post(s, order.id, f"Transferencia {origen} → {destino}",
                [(CTA_DEPOSITOS, monto, 0), (CTA_DEPOSITOS, 0, monto)])
    return close("liquidada", {})


# ═══ Open Finance (gancho Módulo 7) ══════════════════════════════════
def consent_check(s: Session, consent_id: str, alcance: str) -> Consent:
    c = s.get(Consent, consent_id)
    if not c or c.revocado:
        raise DomainError("consentimiento_invalido", "Consentimiento inexistente o revocado")
    vig = c.vigente_hasta if c.vigente_hasta.tzinfo else c.vigente_hasta.replace(tzinfo=timezone.utc)
    if vig < datetime.now(timezone.utc):
        raise DomainError("consentimiento_vencido", "Consentimiento vencido")
    if alcance not in c.alcance.split(","):
        raise DomainError("alcance_insuficiente", f"El consentimiento no cubre {alcance}")
    return c
