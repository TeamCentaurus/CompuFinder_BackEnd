---
paths:
  - "products/**"
  - "specs/**"
---

# Contrato con el frontend

- La lista de lo que el front necesita está en `../compufinder-workspace/docs/contrato-api.md` (B-01…B-86).
  Antes de crear o cambiar un endpoint, leer su fila y la spec que la cubre.
- Al cerrar una tarea: completar **Estado** (`✅ existe`, `🟡 parcial`, `❌ falta`) y **Nombre real** de cada fila
  tocada. Si el nombre real difiere de la propuesta, gana el del backend y se anota (el front traduce en un solo
  lugar: `lib/api.ts` / `lib/django-types.ts`).
- **Los nombres del backend mandan; la estructura la define el front** (ADR 0012). Todo renombre o cambio de forma se
  anota en la fila B-xx en el mismo cambio y genera la tarea del front (`frontend-dev`) dentro de la misma feature:
  `../CompuFinder_FrontEnd/lib/django-types.ts`, `lib/adapters.ts`, `lib/fixtures/` y `docs/api-samples/`.
- Cambio de esquema o API = etiqueta `contrato` y revisión de `contract-reviewer` (repo meta) antes de cerrar.
- Endpoints del catálogo: solo lectura (`GET`), sin datos personales. El único cliente previsto es el servidor de
  Next (BFF) por red interna (A0 del front).
