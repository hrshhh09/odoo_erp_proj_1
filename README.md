# Vestigium

Local prototype of a real-time control and anomaly-detection wrapper around
**Odoo Community Edition 18**.

Odoo stays the system of record. A companion addon writes durable events to a
transactional outbox, signs them, and delivers them to FastAPI middleware. The
middleware stores events, evaluates control rules, and shows alerts on a small
dashboard.

This is an R&D prototype, not a production deployment.

## What is included

- `erp_bridge_demo` — deterministic purchase-to-pay demo data and alert scenarios
- `my_erp_bridge` — event outbox, HMAC webhook delivery, retries
- `middleware` — webhook receiver, projections, rules, alerts, SSE dashboard

## Requirements

- Docker and Docker Compose
- Ports `5432`, `8069`, and `8000` available locally

## Quick start

```bash
cp .env.example .env
# Optional: set a random ERP_BRIDGE_WEBHOOK_SECRET in .env

docker compose up -d --build
```

Create or upgrade the lab database and install the addons:

```bash
docker compose exec -T odoo odoo \
  -d erp_bridge_lab \
  -i erp_bridge_demo,my_erp_bridge \
  --stop-after-init \
  --db_host=db --db_port=5432 --db_user=odoo --db_password=odoo --no-http
```

Then open:

| Service | URL |
|---|---|
| Odoo | http://localhost:8069 |
| Vestigium alerts | http://localhost:8000 |

Default local Postgres credentials in Compose are `odoo` / `odoo`. Change them
if you expose this stack beyond a private machine.

To use a non-default webhook secret:

```bash
export ERP_BRIDGE_WEBHOOK_SECRET='replace-with-a-random-development-secret'
docker compose up -d --build --force-recreate odoo middleware
```

If the variable is unset, Compose falls back to `development-only-change-me`.
Do not use that fallback outside local R&D.

## Repository layout

```text
docker-compose.yml
odoo-custom-addons/
  erp_bridge_demo/
  my_erp_bridge/
middleware/
  app/main.py
IMPLEMENTATION.md
DEMO_PRESENTER_SCRIPT.md
```

## Documentation

- [IMPLEMENTATION.md](IMPLEMENTATION.md) — architecture, rules, and operations
- [DEMO_PRESENTER_SCRIPT.md](DEMO_PRESENTER_SCRIPT.md) — live demo walkthrough

## License

Odoo addons in this repo declare `LGPL-3` in their manifests, matching Odoo
Community. The middleware is prototype code for local R&D. Add a repository
license file before publishing if you intend this as open source.
