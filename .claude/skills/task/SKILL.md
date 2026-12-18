---
name: task
description: Ejecuta una tarea de TASK.md del backend de punta a punta (leer spec → tests → implementar → check/test → revisar → actualizar TASK.md y el contrato B-xx). Usar cuando el usuario diga "/task BE-0xx" o "sigamos con la próxima tarea".
argument-hint: "<BE-ID> [BE-ID ...]   (vacío = próxima tarea pendiente)"
disable-model-invocation: true
---

# /task — ejecutar tareas de TASK.md (backend)

Argumentos: `$ARGUMENTS` (uno o más IDs, p. ej. `BE-003`). Si está vacío, toma la primera pendiente del sprint actual.

## 1. Preparar

1. Lee la tarea en `TASK.md`: "Spec", "Contrato", "Done when" y si está bloqueada.
2. Si tiene `Spec:`, léela en `../compufinder-workspace/specs/backend/`. **Si no está `aprobada`, detente** y muéstrale al dueño las `❓` para que las responda.
3. Lee las filas B-xx en `../compufinder-workspace/docs/contrato-api.md`.
4. Marca la tarea en progreso (`[~]`) en `TASK.md`.

## 2. Implementar

- Una tarea: directamente o con el subagente `backend-implementer`.
- Tests primero, desde la spec (`test_e1_…`, `test_b2_…`).
- Columnas nuevas compatibles con los `INSERT` del scraper.

## 3. Verificar

```bash
uv run python manage.py check
uv run python manage.py test
uv run python manage.py makemigrations --check --dry-run
```

Después, subagente `backend-reviewer` sobre el diff. Corregir lo bloqueante.

## 4. Cerrar

1. `TASK.md`: mover a "Done" con fecha y "pendiente de commit".
2. Contrato del front: Estado y Nombre real de cada fila B-xx tocada.
3. Proponer el commit (archivos explícitos e IDs). En agent teams el commit lo hace el lead con aprobación del dueño (ADR 0015, ajuste 2026-12-17); en una sesión solo de este repo, Claude commitea con aprobación explícita del dueño. El push lo hace el lead. Si hubo migraciones, recordar que
   `migrate` en dev/prod lo corre el dueño.
