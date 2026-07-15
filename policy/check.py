#!/usr/bin/env python3
"""Controles como código (Módulo 3) que hacen cumplir el Módulo 2.

Se ejecuta en el CI sobre cada pull request. Si el plan de olas viola
una dependencia de la migración, el pipeline falla ANTES del despliegue.
El control no es un PDF: es esta compuerta.

Uso: python policy/check.py [ruta/a/waves.yml]
"""
import pathlib
import re
import sys

import yaml

WAVES = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "gateway/waves.yml")
CORE_MAIN = pathlib.Path("core/app/main.py")
fallas: list[str] = []


def check(cond: bool, regla: str, msg: str):
    print(("  PASS  " if cond else "  FAIL  ") + f"[{regla}] {msg}")
    if not cond:
        fallas.append(regla)


plan = yaml.safe_load(WAVES.read_text())
rutas = plan["rutas"]

print("── Política de olas (dependencias del Módulo 2) " + "─" * 22)
check(not (rutas["cuentas"] == "core" and
           (rutas["clientes"] != "core" or rutas["productos"] != "core")),
      "R1", "cuentas=core exige clientes=core y productos=core")

otras = [v for k, v in rutas.items() if k != "contabilidad"]
check(not (rutas["contabilidad"] == "core" and any(v != "core" for v in otras)),
      "R2", "el libro mayor migra en la última ola (una sola verdad contable)")

check(all(o.get("fecha_apagado_legado") for o in plan.get("olas", [])),
      "R3", "toda ola declara fecha de apagado del legado")

print("── Política de código (Módulo 2, L4) " + "─" * 33)
code = CORE_MAIN.read_text()
check("POLICY-GATE:idempotencia" in code and 'alias="Idempotency-Key"' in code,
      "R4", "el endpoint de pagos del core exige Idempotency-Key")

print("── Higiene de secretos " + "─" * 47)
patron = re.compile(r'(password|secret|api[_-]?key)\s*[:=]\s*["\'][^"\']{8,}', re.I)
sucios = [str(p) for p in pathlib.Path(".").rglob("*.py")
          if ".git" not in str(p) and patron.search(p.read_text(errors="ignore"))]
check(not sucios, "R5", f"sin secretos incrustados en el código {sucios or ''}")

print()
if fallas:
    print(f"POLÍTICA: {len(fallas)} regla(s) violada(s): {', '.join(fallas)}. "
          "El plan de olas no se aprueba.")
    sys.exit(1)
print("POLÍTICA: todas las reglas cumplidas. La ola puede desplegarse.")
