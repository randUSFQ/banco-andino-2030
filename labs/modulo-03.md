# Guía de laboratorio · Módulo 3 (CI/CD y controles como código)

El repo trae el golden path mínimo (`.github/workflows/ci.yml`). Ejercicios:

1. **Leer la evidencia como auditor.** Descargue el artefacto `evidencia-despliegue` de una corrida
   y responda: ¿quién aprobó qué y cuándo? ¿Qué falta para que sea evidencia suficiente? Agréguelo.
2. **Nueva compuerta: SBOM.** Añada un job que genere `pip freeze > sbom.txt` por servicio y lo suba
   como artefacto. Discusión: ¿qué pregunta del regulador responde un SBOM?
3. **Romper la política a propósito.** PR con `contabilidad: core` mientras `cuentas: siga`.
   Observe R2 matar el pipeline. Ese es el control ejecutándose, no revisándose.
4. **Secreto incrustado.** Escriba `api_key = "super-secreto-123"` en un .py y abra PR: R5 debe fallar.
5. **Presupuesto de error (discusión).** El compose expone `CHAOS_DOMAIN`: diseñe el SLO del dominio
   savings y decida qué corrida del caos lo consumiría.
