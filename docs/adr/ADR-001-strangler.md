# ADR-001 · Migración por strangler fig con gateway y plan de olas versionado

**Estado:** aceptada · **Fecha:** (completar) · **Decisores:** (completar)

## Contexto
SIGA (1994) sostiene 2.1M cuentas y no puede dar saldos en tiempo real ni APIs a terceros.
La ventana batch (22:00–04:50) choca con la apertura. 78% del presupuesto TI es run.

## Opciones evaluadas
1. **Big-bang** — descartada: reversión teórica con 2.1M cuentas; riesgo catastrófico concentrado.
2. **Encapsular y quedarse** — descartada como destino: hereda la ventana batch; válida solo como táctica.
3. **Strangler fig con plan de olas versionado** — elegida.

## Decisión
Gateway strangler con `waves.yml` como plan ejecutable; dependencias entre olas
validadas por `policy/check.py` en el CI; ACL de identificadores durante la coexistencia;
toda ola con fecha de apagado del legado.

## Consecuencia aceptada
Coexistencia prolongada: doble operación y ACL viva por ~24 meses. El costo se paga
a cambio de reversibilidad por ola.

## Evidencia que obligaría a reabrir
Dos olas consecutivas sin cumplir su fecha de apagado del legado.
