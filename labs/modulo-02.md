# Guía de laboratorio · Módulo 2 sobre el banco de práctica

Cada laboratorio del cuaderno interactivo tiene su contraparte ejecutable aquí.
Requisito: `make up` (o los servicios locales con `python labs/itest.py` como referencia).

## L1 · Autopsia del monolito (30')
1. Ejecute el cierre: `curl -X POST localhost:8080/api/siga/batch` (o pestaña "Batch SIGA" de la consola).
2. Lea `siga/app/main.py` buscando los marcadores `# DEFECTO(n)`. Complete la hoja de L1 con ellos.
3. Verifique la cohesión técnica: el mismo endpoint liquidó intereses **y** escribió `/tmp/buro_diario.txt`.
4. Pregunta de cierre: ¿qué responsabilidades de `CTAMAE` no le pertenecen? Compare con su respuesta del cuaderno.

## L2 · Descomposición BIAN (75')
1. Abra `core/app/models.py`: cada bloque de tablas declara su dominio dueño.
2. Ejercicio: proponga dónde viviría "Customer Position". **No** lo implemente todavía —
   escriba primero su control record y sus operaciones. ¿Posee el saldo consolidado o lo compone?
3. Contraste: ¿qué capacidad ejerce SIGA que el core aún no nombra? (pista: el buró).

## L3 · Prueba de frontera (60')
1. Aplique la checklist de 7 criterios del cuaderno a los dominios `savings` y `payment` leyendo `core/app/services.py`.
2. Evidencia clave: `payment` **nunca** toca `savings_accounts` directamente — llama a `savings_*`.
   Rompa la regla a propósito (edite el saldo desde payment) y discuta qué criterio de la checklist murió.

## L4 · Contrato del dinero (60')
1. `make test` — lea `core/tests/test_saga_pagos.py`: cada test es un fallo del laboratorio (a/b/c).
2. Experimento en vivo (consola, pestaña Transferir):
   - Con `pagos: siga` → "Reintentar" debita dos veces. Con `pagos: core` → `replayed: true`.
3. Sabotaje guiado: comente la puerta de idempotencia en `services.payment_execute`,
   corra `make test` y observe qué falla. Restaure.
4. Compensación: transfiera a `CA-2001` (bloqueada) y verifique en "Libro mayor" el asiento contrario.

## L5 · Plan de olas (75')
1. `gateway/waves.yml` es el plan. Migre `pagos` y `clientes` a `core` en una rama y abra un PR.
2. El CI ejecuta `policy/check.py`. Pruebe también la ola inválida (`cuentas: core` sin clientes): debe FALLAR con R1.
3. Reversión: vuelva `pagos: siga`. Pregunta obligatoria: las órdenes creadas en el core durante
   la ventana, ¿cómo vuelven? (pista: la idempotencia hace segura la re-presentación por el canal).
4. Local sin CI: `make policy`.

## L6 · Build/buy/assemble y ADR (60')
1. Complete `docs/adr/ADR-002-aprovisionamiento.md` con la decisión de su equipo.
2. La consecuencia aceptada y el supuesto crítico son obligatorios: sin ellos el ADR no se aprueba.
