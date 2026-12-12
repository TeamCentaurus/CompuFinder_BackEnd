---
paths:
  - "products/**"
  - "specs/**"
---

# Contrato con el frontend

- La lista de lo que el front necesita está en `../CompuFinder_FrontEnd/docs/backend-requirements.md` (B-01…B-86).
  Antes de crear o cambiar un endpoint, leer su fila y la spec que la cubre.
- Al cerrar una tarea: completar **Estado** (`✅ existe`, `🟡 parcial`, `❌ falta`) y **Nombre real** de cada fila
  tocada. Si el nombre real difiere de la propuesta, gana el del backend y se anota (el front traduce en un solo
  lugar: `lib/api.ts` / `lib/django-types.ts`).
- El front tiene datos de prueba que imitan la respuesta cruda (`../CompuFinder_FrontEnd/lib/django-types.ts`,
  `lib/fixtures/`). Si cambia la forma de una respuesta, avisar para actualizarlos.
- No romper campos que alguien ya consume: renombrar = agregar el nuevo, avisar y quitar el viejo después.
- Endpoints del catálogo: solo lectura (`GET`), sin datos personales. El único cliente previsto es el servidor de
  Next (BFF) por red interna (A0 del front).
