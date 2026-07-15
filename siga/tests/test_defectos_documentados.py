"""Tests que DOCUMENTAN los defectos de SIGA (no los corrigen).

Estos tests PASAN cuando el defecto está presente. Si un día alguien
"arregla" SIGA, los tests fallan y el equipo debe decidir conscientemente:
¿estamos modernizando el legado (mala idea: eso es el strangler al revés)
o extrayendo la capacidad hacia el core (el plan del Módulo 2)?
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATABASE_URL"] = "sqlite:////tmp/siga_test.db"
os.environ["SKIP_SEED"] = "1"
os.environ["BURO_PATH"] = "/tmp/buro_test.txt"

if os.path.exists("/tmp/siga_test.db"):
    os.remove("/tmp/siga_test.db")

from fastapi.testclient import TestClient

from app.main import CTAMAE, Base, SessionLocal, app, engine


def setup_function(_):
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    s = SessionLocal()
    s.add_all([
        CTAMAE(cta=1, ced_cliente="17X", nom_cliente="ANA", cod_producto="01",
               tasa_bp=250, saldo=100000),
        CTAMAE(cta=2, ced_cliente="09X", nom_cliente="BETO", cod_producto="01",
               tasa_bp=250, saldo=50000, marca_buro=True),
        CTAMAE(cta=3, ced_cliente="05X", nom_cliente="MORA", cod_producto="01",
               tasa_bp=250, saldo=-4500, marca_buro=True),
    ])
    s.commit()
    s.close()


client = TestClient(app)


def test_defecto_2_el_reintento_del_canal_debita_dos_veces():
    """El canal no recibió respuesta y reintenta. SIGA no distingue
    reintento de intención: debita otra vez. Compárese con el test
    homólogo del core (test_fallo_b), donde esto es imposible."""
    body = {"origen": 1, "destino": 2, "monto": 10000}
    assert client.post("/siga/transferencias", json=body).status_code == 200
    assert client.post("/siga/transferencias", json=body).status_code == 200  # ¡acepta!
    s = SessionLocal()
    assert s.get(CTAMAE, 1).saldo == 80000   # DOS débitos: el defecto existe
    s.close()


def test_defecto_3_el_cierre_liquida_intereses_Y_genera_el_buro():
    """Cohesión técnica: una llamada, dos responsabilidades de dueños
    distintos. Hallazgo esperado del laboratorio L1."""
    r = client.post("/siga/batch/cierre").json()
    assert r["cuentas_liquidadas"] == 3
    assert r["registros_buro"] == 2          # la negativa (cta 3) y la marcada (cta 2)
    with open("/tmp/buro_test.txt") as f:
        assert len(f.read().splitlines()) == 2


def test_defecto_4_el_interes_no_existe_hasta_el_cierre():
    s = SessionLocal()
    assert s.get(CTAMAE, 1).int_acum == 0    # intradía: el devengo no está
    s.close()
    client.post("/siga/batch/cierre")
    s = SessionLocal()
    assert s.get(CTAMAE, 1).int_acum > 0     # solo el batch lo materializa
    s.close()
