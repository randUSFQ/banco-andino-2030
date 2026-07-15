#!/usr/bin/env python3
"""Prueba de integración de extremo a extremo del banco de práctica.

Recorre el guion del Módulo 2 completo:
  ola 0 (todo SIGA) → doble débito → migración de ola 2 → política →
  idempotencia con ACL → compensación → libro mayor → batch en coexistencia.

Uso: python labs/itest.py   (desde la raíz del repo, sin docker)
"""
import os
import shutil
import subprocess
import sys
import time

import httpx
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WAVES = "/tmp/itest_waves.yml"
PROCS = []


def start(name, args, env):
    p = subprocess.Popen(args, cwd=ROOT, env={**os.environ, **env},
                         stdout=open(f"/tmp/{name}.log", "w"),
                         stderr=subprocess.STDOUT)
    PROCS.append(p)


def wait(url, tries=40):
    for _ in range(tries):
        try:
            httpx.get(url, timeout=1)
            return
        except Exception:
            time.sleep(0.25)
    raise SystemExit(f"servicio no respondió: {url}")


def paso(titulo):
    print(f"\n═══ {titulo} " + "═" * max(0, 58 - len(titulo)))


ok = True


def check(cond, msg):
    global ok
    print(("  ✔ " if cond else "  ✘ ") + msg)
    ok = ok and cond


def main():
    for f in ("/tmp/itest_siga.db", "/tmp/itest_core.db"):
        if os.path.exists(f):
            os.remove(f)
    shutil.copy(os.path.join(ROOT, "gateway/waves.yml"), WAVES)

    uv = [sys.executable, "-m", "uvicorn", "app.main:app"]
    start("siga", uv + ["--app-dir", "siga", "--port", "8001"],
          {"DATABASE_URL": "sqlite:////tmp/itest_siga.db"})
    start("core", uv + ["--app-dir", "core", "--port", "8000"],
          {"DATABASE_URL": "sqlite:////tmp/itest_core.db"})
    start("gw", uv + ["--app-dir", "gateway", "--port", "8080"],
          {"CORE_URL": "http://localhost:8000", "SIGA_URL": "http://localhost:8001",
           "WAVES_FILE": WAVES})
    for u in ("http://localhost:8001/health", "http://localhost:8000/health",
              "http://localhost:8080/health"):
        wait(u)
    c = httpx.Client(base_url="http://localhost:8080", timeout=10)

    paso("OLA 0 · todo el tráfico va a SIGA")
    r = c.get("/api/cuentas/100001").json()
    check(r["saldo"] == 150000, f"cuenta 100001 responde desde SIGA, saldo {r['saldo']}")
    body = {"origen": "100001", "destino": "100002", "monto": 10000}
    idem = {"Idempotency-Key": "CANAL-REP-000001"}
    c.post("/api/pagos", json=body, headers=idem)
    c.post("/api/pagos", json=body, headers=idem)  # reintento del canal
    saldo = c.get("/api/cuentas/100001").json()["saldo"]
    check(saldo == 130000,
          f"REINTENTO debitó DOS veces (saldo {saldo}): DEFECTO 2 demostrado en vivo")
    check(c.get("/api/contabilidad").status_code == 501,
          "libro mayor responde 501: SIGA no tiene doble partida (DEFECTO 5)")

    paso("MIGRACIÓN · ola 2: clientes y pagos → core (editar waves.yml)")
    w = yaml.safe_load(open(WAVES))
    w["rutas"]["clientes"], w["rutas"]["pagos"] = "core", "core"
    yaml.dump(w, open(WAVES, "w"), allow_unicode=True, sort_keys=False)
    pol = subprocess.run([sys.executable, "policy/check.py", WAVES],
                         cwd=ROOT, capture_output=True, text=True)
    check(pol.returncode == 0, "policy/check.py aprueba la ola (R1–R5)")

    w2 = dict(w, rutas={**w["rutas"], "cuentas": "core", "clientes": "siga"})
    yaml.dump(w2, open("/tmp/itest_mala.yml", "w"))
    mala = subprocess.run([sys.executable, "policy/check.py", "/tmp/itest_mala.yml"],
                          cwd=ROOT, capture_output=True, text=True)
    check(mala.returncode == 1,
          "…y RECHAZA la ola inválida (cuentas antes que clientes viola R1)")

    paso("OLA 2 ACTIVA · pagos por el core, ACL traduce cuentas SIGA")
    idem2 = {"Idempotency-Key": "CANAL-NEW-000042"}
    r1 = c.post("/api/pagos", json=body, headers=idem2).json()
    r2 = c.post("/api/pagos", json=body, headers=idem2).json()
    check(r1["estado"] == "liquidada" and r1["origen"] == "CA-1001",
          f"ACL tradujo 100001→CA-1001 y la orden quedó {r1['estado']}")
    check(r2["replayed"] is True, "el reintento devolvió replayed=true (cero efectos)")
    saldo_core = httpx.get("http://localhost:8000/savings/cuentas/CA-1001").json()["saldo"]
    check(saldo_core == 140000, f"UN solo débito en el core (saldo {saldo_core})")

    paso("COMPENSACIÓN · crédito a cuenta bloqueada")
    r = c.post("/api/pagos", json={"origen": "CA-1001", "destino": "CA-2001",
                                   "monto": 5000},
               headers={"Idempotency-Key": "CANAL-CMP-000007"}).json()
    check(r["estado"] == "compensada", "la orden quedó compensada, no borrada")
    saldo_core = httpx.get("http://localhost:8000/savings/cuentas/CA-1001").json()["saldo"]
    check(saldo_core == 140000, "el saldo del origen quedó restituido por asiento contrario")
    asientos = httpx.get("http://localhost:8000/ledger/asientos").json()
    check(any("COMP" in a["ref"] for a in asientos),
          f"el libro mayor registra el asiento de compensación ({len(asientos)} asientos)")

    paso("COEXISTENCIA · el batch de SIGA sigue vivo")
    b = c.post("/api/siga/batch").json()
    check(b["cuentas_liquidadas"] >= 3,
          f"cierre nocturno liquidó {b['cuentas_liquidadas']} cuentas y generó buró "
          f"({b['registros_buro']} registros): DEFECTO 3 visible")

    paso("RESULTADO")
    print("  TODOS LOS PASOS EN VERDE" if ok else "  HAY PASOS EN ROJO")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        code = main()
    finally:
        for p in PROCS:
            p.terminate()
        time.sleep(0.5)
        for p in PROCS:
            if p.poll() is None:
                p.kill()
    sys.exit(code)
