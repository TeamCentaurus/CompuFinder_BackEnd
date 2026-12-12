---
paths:
  - "**"
---

# Seguridad

- Nunca leer, imprimir ni commitear `.env`, claves de cuenta de servicio (`scp-compufinder-*.json`), `*.tfstate`,
  `*.tfvars` ni certificados (`config/certbot/certs/`). Para saber qué variables existen: `.env.example`.
- **Ningún secreto en código ni en comentarios** (tampoco "de ejemplo"): solo variables de entorno vía
  `django-environ`. Si aparece uno, avisar al dueño de inmediato: hay que rotarlo, no solo borrarlo (queda en el
  historial de git).
- `prod.py`: `DEBUG = False`, `ALLOWED_HOSTS` explícito, cookies `Secure`.
- Endpoints públicos de solo lectura con throttling (`AnonRateThrottle`) mientras Django tenga puerto público.
- Nada de `makemigrations` en el arranque del contenedor: las migraciones se generan en desarrollo y se commitean.
- Plan de red y secretos: `docs/infraestructura.md`.
