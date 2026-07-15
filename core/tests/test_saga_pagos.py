"""Tests del laboratorio L4: la mecánica del dinero distribuido.

Cada test corresponde a un fallo inyectado en el laboratorio:
  (a) crédito al destino falla        → compensación con asiento contrario
  (b) el canal reintenta              → idempotencia: mismo resultado, un débito
  (c) caída tras la reserva           → la reserva expira y el disponible vuelve

Ejercicio propuesto en clase: comentar la puerta de idempotencia en
services.payment_execute y observar qué tests se rompen y por qué.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATABASE_URL"] = "sqlite://"     # en memoria
os.environ["SKIP_SEED"] = "1"

import pytest
from sqlalchemy import select

from app import services as svc
from app.db import Base, SessionLocal, engine
from app.models import Account, Entry, Party, PaymentOrder, Product


@pytest.fixture()
def s():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    ses = SessionLocal()
    ses.add_all([
        Party(id="P-1", identificacion="1700000001", nombre="Ana", verificado=True),
        Party(id="P-2", identificacion="1700000002", nombre="Beto", verificado=True),
        Product(code="AHO", nombre="Ahorro", tasa_anual_bp=250),
        Account(id="CA-A", party_id="P-1", product_code="AHO", saldo=100000),
        Account(id="CA-B", party_id="P-2", product_code="AHO", saldo=50000),
        Account(id="CA-X", party_id="P-2", product_code="AHO",
                saldo=10000, estado="bloqueada"),
    ])
    ses.commit()
    yield ses
    ses.close()


def test_transferencia_liquidada_con_asiento_cuadrado(s):
    r = svc.payment_execute(s, "IDEM-0001-FELIZ", "CA-A", "CA-B", 25000)
    s.commit()
    assert r["estado"] == "liquidada"
    assert s.get(Account, "CA-A").saldo == 75000
    assert s.get(Account, "CA-B").saldo == 75000
    entries = list(s.scalars(select(Entry)))
    assert sum(e.debe for e in entries) == sum(e.haber for e in entries) == 25000


def test_fallo_b_reintento_del_canal_no_duplica_el_debito(s):
    r1 = svc.payment_execute(s, "IDEM-0002-RETRY", "CA-A", "CA-B", 10000)
    s.commit()
    r2 = svc.payment_execute(s, "IDEM-0002-RETRY", "CA-A", "CA-B", 10000)
    s.commit()
    assert r1["estado"] == r2["estado"] == "liquidada"
    assert r2["replayed"] is True                      # mismo resultado, cero efectos
    assert s.get(Account, "CA-A").saldo == 90000       # UN solo débito
    assert len(list(s.scalars(select(PaymentOrder)))) == 1


def test_fallo_a_credito_falla_y_se_compensa_no_se_borra(s):
    r = svc.payment_execute(s, "IDEM-0003-BLOQ", "CA-A", "CA-X", 5000)
    s.commit()
    assert r["estado"] == "compensada"
    assert s.get(Account, "CA-A").saldo == 100000      # restituido…
    movs = [m.tipo for m in s.scalars(select(svc.Movement).where(
        svc.Movement.account_id == "CA-A"))]
    assert movs == ["debito", "credito"]               # …con AMBOS movimientos visibles
    entries = list(s.scalars(select(Entry)))
    assert sum(e.debe for e in entries) == sum(e.haber for e in entries)


def test_fallo_c_caida_tras_la_reserva_expira_sola(s):
    rsv = svc.savings_reserve(s, "CA-A", 40000, ttl_s=0, ref="PO-CAIDA")
    s.commit()
    # el proceso "murió" aquí: nadie confirma, nadie libera, nadie se entera
    assert svc.savings_available(s, "CA-A") == 100000  # el disponible volvió solo
    s.commit()
    assert s.get(svc.Reservation, rsv.id).estado == "expirada"


def test_fondos_insuficientes_rechaza_sin_efectos(s):
    r = svc.payment_execute(s, "IDEM-0004-POBRE", "CA-B", "CA-A", 999999)
    s.commit()
    assert r["estado"] == "rechazada"
    assert r["motivo"] == "fondos_insuficientes"
    assert s.get(Account, "CA-B").saldo == 50000


def test_asiento_descuadrado_no_entra_al_libro(s):
    with pytest.raises(svc.DomainError):
        svc.ledger_post(s, "X", "asiento roto", [("2110", 100, 0), ("2110", 0, 99)])
