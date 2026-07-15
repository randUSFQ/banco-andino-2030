# Banco Andino — banco de práctica del programa

Infraestructura ejecutable del programa **AI-Driven Banking Architecture &
Digital Transformation (USFQ)**. Es el caso Banco Andino / SIGA del Módulo 2,
convertido en código: un núcleo legado con sus defectos documentados, un core
componible con los patrones correctos, un gateway strangler cuyo plan de olas
es un archivo versionado, y un pipeline de CI que hace cumplir las reglas del
módulo como políticas ejecutables.

```
canal (frontend :3000)
        │
        ▼
gateway strangler (:8080) ── waves.yml decide capacidad por capacidad
        │                      │
   ┌────┴─────┐          policy/check.py (CI) valida R1–R5
   ▼          ▼
SIGA (:8001)  core componible (:8000)
legado 1994   party │ product │ savings │ payment │ ledger │ open
DEFECTOS 1–5  (un contenedor o uno por dominio: DOMAINS=...)
   └────┬─────┘
        ▼
   PostgreSQL (:5432)  — sqlite en laboratorio local
```

## Arranque

Con Docker (recomendado para el aula):

```bash
make up        # consola http://localhost:3000 · gateway http://localhost:8080
make down
```

Sin Docker (portátil del estudiante):

```bash
pip install -r core/requirements.txt pyyaml
make test      # tests de core y SIGA
make policy    # controles como código sobre el plan de olas
python labs/itest.py   # guion completo del Módulo 2, de extremo a extremo
```

## Qué es cada pieza

| Pieza | Qué enseña |
|---|---|
| `siga/` | El legado. Cinco defectos marcados `# DEFECTO(n)`: tabla maestra CTAMAE, transferencias sin idempotencia, batch con cohesión técnica (intereses + buró), interés inexistente hasta el cierre, sin doble partida. Sus tests **pasan cuando el defecto existe**. |
| `core/` | El core componible. Dominios con frontera BIAN (party, product, savings, payment, ledger, open). Reserva con vigencia, idempotencia en la puerta, compensación con asiento contrario, outbox de eventos. `DOMAINS` controla qué dominios monta cada contenedor: la topología cambia, el código no. |
| `gateway/` | El strangler. `waves.yml` **es** el plan de migración; la ACL traduce cuentas SIGA↔core durante la coexistencia. Revertir una ola = editar una línea… y responder qué pasa con los datos escritos en la ventana. |
| `policy/check.py` | Controles como código: R1 (cuentas exige clientes+productos), R2 (libro mayor al final), R3 (toda ola con fecha de apagado), R4 (pagos exige Idempotency-Key), R5 (sin secretos). El CI lo ejecuta en cada PR. |
| `.github/workflows/ci.yml` | Golden path: lint → tests → política → build → **evidencia** (artefacto JSON: quién, qué, cuándo). |
| `frontend/` | Consola de operación: cuentas, transferencias con reintento, libro mayor, plan de olas en vivo, batch. |

## Mapa a los módulos del programa

| Módulo | Cómo usa este repo |
|---|---|
| **2 · Core y BIAN** | Es su hábitat natural. `labs/modulo-02.md` mapea L1–L6 a acciones concretas sobre el código. |
| **3 · Cloud, Platform Eng, DevSecOps** | El workflow de CI es el golden path del laboratorio: se agregan compuertas (SAST, SBOM), se rompe la política a propósito, se lee el artefacto de evidencia como lo leería un auditor. |
| **4 · Data Mesh y gobierno** | La tabla `events_outbox` (endpoint `/ledger/eventos`) es la materia prima: el laboratorio construye el producto de dato "Cliente 360" con contrato, consumiendo el outbox. |
| **5 · IA generativa y agentes** | El copiloto del laboratorio se conecta a las APIs del core (OpenAPI en `/docs`); el ejercicio de agente con permisos usa `payment` con aprobación humana fuera del modelo. |
| **6 · Resiliencia y DORA** | `CHAOS_DOMAIN=savings` tumba un dominio: el ejercicio de mesa mide la degradación real contra la tolerancia de interrupción declarada. |
| **7 · Open Finance e ISO 20022** | Dominio `open`: consentimiento como entidad con ciclo de vida (`/open/saldos` exige `X-Consent-Id`, revocación incluida). El laboratorio agrega FAPI y mensajes pacs sobre esta base. |
| **8 · Proyecto final** | El repo es el punto de partida del banco digital 2030: la arquitectura objetivo del equipo se defiende mostrando qué de esto se conserva, qué se reemplaza y con qué ADR. |

## Datos de laboratorio

| Mundo | Identificador | Nota |
|---|---|---|
| SIGA | cuentas `100001`, `100002`, `100003` | la 100003 está en negativo y marcada a buró |
| core | `CA-1001`, `CA-1002`, `CA-2001` | la CA-2001 está **bloqueada**: provoca la compensación |
| ACL | `100001↔CA-1001`, `100002↔CA-1002` | coexistencia de identificadores |
| open | consentimiento `CON-DEMO1` | alcance `saldos:leer`, revocable |

El dinero está en **centavos enteros**. Nunca en punto flotante. Esa también es una lección.

## Advertencia docente

Este repositorio es material de enseñanza. SIGA está mal a propósito y debe
seguir estándolo; el core ilustra patrones, no es un producto bancario. Nada
de esto debe usarse para operar dinero real.
