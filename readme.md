# CompuFinder Backend

API REST de CompuFinder (Django 5.2 + DRF) y dueño del esquema `products_*`.

- **Contexto global, arquitectura y contratos:** [`compufinder-workspace`](https://github.com/TeamCentaurus/compufinder-workspace)
  (`../compufinder-workspace` en local).
- **Endpoints y campos:** `../compufinder-workspace/docs/contrato-datos.md` §3 y `contrato-api.md`.
- **Instalar, correr y testear:** `CLAUDE.md` de este repo (sección Comandos).

Los endpoints del catálogo (`/api/v1/products/…`) son `GET` sin autenticación, con límite de pedidos, y solo se
exponen en la red interna para el servidor de Next (BFF). `/api/v1/auth/…` (JWT) queda para el login post-MVP.
