# Spec: [nombre de la feature]

> **Estado:** `borrador` | `en revisión` | `aprobada` | `reemplazada`
> **Hito:** [N] · **Tareas:** T-0xx, T-0xx
> **Contrato:** filas B-xx de `../CompuFinder_FrontEnd/docs/backend-requirements.md`
> **Fuentes:** código actual (`products/…`), `docs/infraestructura.md`
> **Aprobada por:** [dueño] el [AAAA-MM-DD] (vacío mientras sea borrador)

Cómo usar esta plantilla:

- La IA redacta; el dueño aprueba. Solo se implementa una spec en estado `aprobada`.
- Cada escenario debe poder convertirse en un test sin leer el código.
- Lo que el contrato B-xx no resuelve va en "Decisiones abiertas" con `❓`, nunca se inventa.
- Si la spec y el contrato chocan, gana el contrato: se acuerda el cambio con el front, se actualiza la fila B-xx y después la spec.

---

## 1. Objetivo

Qué problema del usuario resuelve, en 2–3 frases. Sin detalles de implementación.

## 2. Alcance

**Incluye:**

- …

**No incluye** (y dónde se resuelve):

- …

## 3. Contrato de datos

Endpoints, parámetros y forma exacta de la respuesta JSON (lo que verá el front). Cambios de modelo y migraciones.

```http
GET /api/v1/products/ejemplo/?param=valor
```

```json
{ "campo": "valor" }
```

## 4. Reglas

Reglas de negocio numeradas (R1, R2…). Cada una con su fórmula o condición exacta.

- **R1.** …

## 5. Escenarios

Cada escenario es una petición HTTP y su respuesta (se prueba con `APITestCase`).
Formato: **Dado** (estado inicial) / **Cuando** (acción o render) / **Entonces** (resultado observable).
Numerados para que cada test los cite (`it('E3: …')`).

- **E1.** Dado … cuando … entonces …

## 6. Casos borde

Datos faltantes, vacíos, extremos, errores. Cada uno con su resultado esperado.

- **B1.** …

## 7. Rendimiento y seguridad

- Consultas por request (sin N+1), índices, permisos, throttling.

## 8. Criterios de aceptación

Checklist final. La tarea está terminada cuando todo está marcado.

- [ ] Todos los escenarios (E*) y casos borde (B*) tienen un test que pasa.
- [ ] `manage.py check`, `manage.py test` y `makemigrations --check --dry-run` pasan.
- [ ] Las migraciones no rompen los `INSERT` de Airflow (columnas nuevas nullable o con default en la base).
- [ ] Filas B-xx actualizadas (Estado y Nombre real) en el contrato del front.

## 9. Decisiones abiertas

Preguntas que el dueño debe responder antes de aprobar. Cada una con la recomendación de la IA.

- ❓ **D1.** … *Recomendación:* …

## 10. Historial

- [AAAA-MM-DD]: borrador inicial.
