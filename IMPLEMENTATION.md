# Vestigium Prototype Implementation

## 1. Purpose and Current Scope

This repository contains a working local prototype of Vestigium, a real-time
control and anomaly-detection wrapper around Odoo Community Edition 18.

The implementation currently provides:

- A deterministic Odoo demo-data addon for one clean purchase-to-pay baseline.
- Controlled Odoo records for seven priority alert scenarios.
- An Odoo companion addon with a persistent transactional event outbox.
- Signed asynchronous event delivery with retries.
- A FastAPI middleware receiver with event deduplication and projections.
- Seven rule evaluations and durable alert records.
- A small alert dashboard and a Server-Sent Events (SSE) stream.

Odoo remains the system of record. Business records are created through the
Odoo ORM; the middleware does not write directly to the Odoo database.

## 2. Runtime Architecture

```mermaid
flowchart LR
    UI[Odoo UI or Demo Wizard] --> ORM[Odoo ORM]
    ORM --> DATA[(erp_bridge_lab)]
    ORM --> HOOKS[Lifecycle Hooks]
    HOOKS --> OUTBOX[(event.outbox)]
    CRON[Odoo Cron] --> DISPATCH[Outbox Dispatcher]
    OUTBOX --> DISPATCH
    DISPATCH -->|HTTPS-style webhook in local Docker network| API[FastAPI Middleware]
    API --> EVENTS[(bridge_event)]
    API --> PROJ[(bridge_projection)]
    API --> RULES[Rule Evaluation]
    RULES --> ALERTS[(bridge_alert)]
    ALERTS --> DASH[Alert API and Dashboard]
    API --> SSE[SSE Subscribers]
```

The local Docker deployment has three services:

| Service | Technology | Port | Purpose |
|---|---|---:|---|
| `db` | PostgreSQL 16 | `5432` | Odoo database and prototype middleware tables |
| `odoo` | Odoo Community 18 | `8069` | ERP, demo data, lifecycle hooks, and outbox |
| `middleware` | FastAPI/Python 3.12 | `8000` | Webhook, projections, rules, alerts, SSE, and dashboard |

The Compose definition is in `docker-compose.yml`.

## 3. Repository Components

```text
odoo-custom-addons/
  erp_bridge_demo/
    models/demo_scenario.py
    models/generate_demo_data.py
    views/demo_scenario_views.xml
  my_erp_bridge/
    models/event_outbox.py
    models/res_partner.py
    models/purchase_order.py
    models/stock_picking.py
    models/account_move.py
    models/account_payment.py
    models/res_users.py
    data/ir_cron.xml
    views/event_outbox_views.xml
middleware/
  Dockerfile
  requirements.txt
  app/main.py
```

### `erp_bridge_demo`

Development-only addon that creates deterministic master data, transactions,
and scenario registry records. It depends on Contacts, Purchase, Inventory,
and Accounting.

### `my_erp_bridge`

Companion addon that observes selected Odoo lifecycle transitions and writes
event facts to `event.outbox` in the same database transaction as the source
change. It also contains the asynchronous dispatcher and administrator views.

### `middleware`

FastAPI service that authenticates webhook requests, deduplicates events,
updates projections, evaluates rules, stores alerts, and publishes an SSE
notification after accepted events.

## 4. Demo Data Implementation

The transient model `erp.bridge.demo.data` owns data generation. It is exposed
under **ERP Bridge Demo > Generate Demo Data** in Odoo.

Two actions are available:

- **Generate Alert #9** creates or refreshes the duplicate-vendor data.
- **Generate Remaining Data** creates the master data, clean baseline, and
  scenarios 11, 12, 18, 19, 22, and 29.

### Idempotency strategy

The generator searches for stable markers before creating records:

| Record | Stable marker field | Example |
|---|---|---|
| Vendor | `res.partner.ref` | `ERP-DEMO-VENDOR-COPPER` |
| Product | `product.product.default_code` | `ERP-DEMO-BEARING` |
| Purchase order | `purchase.order.partner_ref` | `ERP-DEMO-A12-PO` |
| Vendor bill | `account.move.ref` | `ERP-DEMO-A12-BILL` |
| Scenario | `demo.scenario.code` | `TEST-ALERT-12-PRICE-VARIANCE` |
| User | `res.users.login` | `erp.demo.purchase.manager` |

Existing records are reused or refreshed. Posted accounting records are not
recreated or modified beyond linking a missing invoice origin where required.

### Company and warehouse

The active Odoo company is configured as:

- Name: `Nova Components India Pvt Ltd`
- Currency: INR
- Timezone: `Asia/Kolkata`
- Fiscal year end: March 31

The existing warehouse stock location is retained, and these internal
sublocations are created below the warehouse view location:

- Raw Materials
- Production
- Finished Goods
- Scrap
- Rejected

Together with `WH/Stock`, this provides the six planned warehouse locations.

### Products

| Internal reference | Product | Unit |
|---|---|---|
| `ERP-DEMO-STEEL-2MM` | Steel Sheet 2mm | kg |
| `ERP-DEMO-COPPER-WIRE` | Copper Wire | kg |
| `ERP-DEMO-BEARING` | Industrial Bearing | units |
| `ERP-DEMO-MOTOR` | Finished Motor Unit | units |
| `ERP-DEMO-SCRAP-STEEL` | Scrap Steel | kg |
| `ERP-DEMO-SCRAP-COPPER` | Scrap Copper | kg |

All products are storable and enabled for purchasing.

### Vendors

The baseline master data includes:

- ABC Steel Suppliers Pvt Ltd
- Maharashtra Bearings Ltd
- CopperLine Industries
- Industrial Spares India
- Apex Industrial Traders

Scenario 09 additionally creates two normal control vendors and two deliberately
related vendors with matching contact, GST, PAN, and bank-account data.

### Users and roles

The generator creates one user for each planned operational role:

| Login | Role/group |
|---|---|
| `erp.demo.purchase.officer` | Purchase User |
| `erp.demo.warehouse.officer` | Inventory User |
| `erp.demo.accounts.payable` | Invoicing |
| `erp.demo.purchase.manager` | Purchase Manager |
| `erp.demo.finance.manager` | Accounting Administrator |
| `erp.demo.system.admin` | Settings/System Administration |

The separate `erp.demo.role.conflict` user intentionally receives both Purchase
Manager and Accounting Administrator access for scenario 29.

### Clean purchase-to-pay baseline

The clean baseline creates the following complete workflow:

```text
Vendor
  -> confirmed purchase order
  -> completed incoming receipt
  -> posted vendor bill
  -> posted outbound payment
```

The scenario registry stores this run as `ERP-DEMO-CLEAN-BASELINE` with an
expected result of `no_alert`.

### Controlled scenarios

| Scenario | Generated evidence | Intended result |
|---|---|---|
| `TEST-ALERT-09-DUPLICATE-VENDOR` | Similar vendor names and identical contact, tax, and bank data | Critical duplicate/related-vendor alert |
| `TEST-ALERT-11-MISSING-GRN` | Confirmed PO and posted bill; incoming receipt remains open | High missing-GRN alert |
| `TEST-ALERT-12-PRICE-VARIANCE` | Completed receipt, PO at INR 100/unit, bill at INR 112/unit | High price-variance alert |
| `TEST-ALERT-18-DUPLICATE-INVOICE` | Two clean purchase flows with bills matching vendor, amount, product, and date | Critical duplicate-invoice alert |
| `TEST-ALERT-19-FICTITIOUS-INVOICE` | Posted INR 600,000 bill with no PO or receipt | High fictitious-invoice alert |
| `TEST-ALERT-22-BANK-CHANGE` | Clean PO/receipt/bill followed by vendor bank-account change | Critical bank-change alert |
| `TEST-ALERT-29-ROLE-CONFLICT` | One user with purchasing and accounting administration | Critical role-conflict alert |

Each run is represented by `demo.scenario`, including its status, expected
result, description, and comma-separated source model/record identifiers.

## 5. Odoo Event Capture

Lifecycle hooks are implemented as model inheritance overrides. Hooks call
`super()` first where appropriate and enqueue the event only after the relevant
Odoo operation succeeds. Because the outbox insert uses the same Odoo cursor,
the source update and event record commit or roll back together.

### Emitted event types

| Event type | Odoo model/control point | Trigger |
|---|---|---|
| `vendor.created` | `res.partner.create` | A partner is created with `supplier_rank > 0` |
| `vendor.updated` | `res.partner.write` | An existing/current vendor is updated |
| `vendor.updated` | `res.partner.bank.create/write` | A vendor bank account is created or changed |
| `purchase_order.confirmed` | `purchase.order.write` | State transitions into `purchase` |
| `receipt.validated` | `stock.picking.write/button_validate` | Incoming picking transitions into `done` |
| `vendor_bill.created` | `account.move.create` | An `in_invoice` move is created |
| `vendor_bill.posted` | `account.move.write` | Vendor bill transitions into `posted` |
| `vendor_bill.payment_state_changed` | `account.move.write` | Bill payment state changes |
| `payment.posted` | Payment journal-entry transition | Outbound payment move becomes posted |
| `user.roles_updated` | `res.users.write` | `groups_id` changes |

Receipt capture uses both `write` and `button_validate` because Odoo 18 may
complete stock operations through internal paths that do not expose a final
state transition through the expected override. The button hook checks the
outbox before enqueueing to avoid duplicate receipt events.

Odoo 18 links a payment journal entry through `account.move.origin_payment_id`;
that relation is used to emit `payment.posted`.

### Payload construction

Each model implements `_erp_bridge_payload()` with rule-relevant fields. For
example, a posted vendor bill includes:

- Bill identity, reference, date, state, and payment state.
- Partner, amount, and currency.
- Related purchase-order IDs.
- Completed receipt IDs.
- Product, quantity, invoice unit price, and PO unit price for each line.

Vendor payloads contain contact and tax attributes plus bank account tokens.
The current token is Odoo's `sanitized_acc_number`; it removes formatting but is
not a cryptographic hash.

Date values are converted to strings before insertion into Odoo's JSON field.

### Scenario marker extraction

`scenario_code()` checks source marker fields (`ref`, `partner_ref`,
`invoice_origin`, and `origin`) for alert identifiers and adds a scenario code
to the event when a known marker is present.

This is test traceability metadata, not part of normal production detection.

## 6. Transactional Outbox

The `event.outbox` model contains:

| Field | Purpose |
|---|---|
| `model`, `record_id` | Odoo source identity |
| `event_type` | Stable business event name |
| `payload_json` | Actor, changed fields, record snapshot, and optional scenario |
| `state` | `pending`, `processing`, `sent`, `retry`, or `failed` |
| `attempts` | Delivery-attempt count |
| `next_attempt_at` | Retry scheduling timestamp |
| `sent_at` | Successful delivery timestamp |
| `error` | Last delivery error, truncated to 4,000 characters |
| `tenant_id` | Company partner reference or `company-<id>` fallback |
| `occurred_at` | Event creation timestamp |
| `schema_version` | Currently `1.0` |

### Dispatch process

An Odoo cron runs once per minute and calls `dispatch_pending()`.

The dispatcher:

1. Selects up to 50 `pending` or due `retry` rows.
2. Uses `FOR UPDATE SKIP LOCKED` to avoid two workers claiming the same rows.
3. Marks each selected row `processing`.
4. Builds a canonical compact JSON body with sorted keys.
5. Delivers the event with a 10-second request timeout.
6. Marks successful deliveries `sent`.
7. Marks failures `retry`, with exponential delays capped at 60 minutes.
8. Marks an event `failed` after eight failed attempts.

The administrator can inspect the outbox under **Vestigium > Event Outbox** and
manually return `retry` or `failed` rows to `pending`.

## 7. Authentication and Delivery Contract

The dispatcher signs:

```text
<X-Event-Timestamp>.<raw request body>
```

using HMAC-SHA256 and the shared webhook secret.

Headers:

```text
Content-Type: application/json
X-Odoo-Tenant: <tenant_id>
X-Event-Id: outbox-<outbox_id>
X-Event-Timestamp: <UTC timestamp ending in Z>
X-HMAC-Signature: <lowercase hexadecimal digest>
```

Representative body:

```json
{
  "actor": {
    "login": "admin",
    "user_id": 2
  },
  "changed_fields": ["state"],
  "event_id": "outbox-100",
  "event_type": "vendor_bill.posted",
  "model": "account.move",
  "occurred_at": "2026-09-09 07:30:00Z",
  "record": {
    "amount_total": 128800.0,
    "partner_id": 25,
    "purchase_order_ids": [3],
    "receipt_ids": [3],
    "state": "posted"
  },
  "record_id": 4,
  "schema_version": "1.0",
  "tenant_id": "company-1"
}
```

The middleware rejects malformed timestamps, signatures that do not match with
constant-time comparison, and timestamps outside a five-minute freshness
window. It also verifies that tenant and event IDs in the headers match the
body.

## 8. Middleware Persistence

The FastAPI lifespan handler creates three tables if they do not exist.

### `bridge_event`

Append-only accepted event store. `(tenant_id, event_id)` is unique, which makes
at-least-once delivery idempotent at the receiver.

### `bridge_projection`

Latest snapshot per `(tenant_id, model, record_id)`. The previous projection is
loaded before evaluating a new event, which enables change rules such as vendor
bank-account modification.

### `bridge_alert`

Alert records contain tenant, rule code/version, severity, status, title,
source event ID, and JSON evidence. `(tenant_id, rule_code, event_id)` is unique
to prevent the same event from creating the same alert twice.

All middleware queries used for events, projections, rules, and alert listing
include `tenant_id`.

### Receiver transaction order

For each accepted webhook:

1. Validate timestamp and HMAC.
2. Validate header/body identities.
3. Insert the event with `ON CONFLICT DO NOTHING`.
4. Return `{"status": "duplicate"}` if the event already exists.
5. Read the previous projection.
6. Evaluate applicable rules and insert alerts.
7. Upsert the latest projection.
8. Commit the database transaction.
9. Notify current in-process SSE subscribers.

## 9. Implemented Rules

### Alert 09: duplicate or related vendor

Evaluated on `vendor.created` and `vendor.updated`.

A critical alert is created when another vendor projection in the same tenant
has any equal non-empty value among:

- GST/VAT
- Company registry/PAN
- Phone
- Email
- Sanitized bank-account number

The evidence contains matching field names and the related partner ID.

### Alert 11: invoice without matching receipt/GRN

Evaluated on `vendor_bill.posted`.

A high alert is created when the bill has at least one linked PO but no linked
completed receipt.

### Alert 12: invoice price variance

Evaluated on `vendor_bill.posted`.

A high alert is created when any invoice line satisfies:

$$
\text{invoice unit price} > 1.05 \times \text{PO unit price}
$$

### Alert 18: duplicate invoice

Evaluated on `vendor_bill.posted`.

A critical alert is created when a different bill projection in the same tenant
matches all of:

- Vendor
- Total amount
- Invoice date

The matched bill record ID is included in evidence.

### Alert 19: potential fictitious invoice

Evaluated on `vendor_bill.posted`.

A high alert is created when the bill has no linked PO and its total exceeds
INR 500,000.

### Alert 22: vendor bank-account change

Evaluated on `vendor.updated`.

A critical alert is created when the projected bank-token list differs from the
previous projection. Evidence contains the before and after lists.

### Alert 29: incompatible roles

Evaluated on `user.roles_updated`.

A critical alert is created when the user's group names contain purchasing
access and either accounting or invoicing access.

## 10. API and User Interface

### Webhook

```text
POST /webhooks/odoo
```

Returns HTTP `202` with `accepted` or `duplicate` status after authentication.

### Alerts API

```text
GET /api/alerts?tenant_id=company-1
```

Returns up to 100 newest alerts for the requested tenant.

### Event stream

```text
GET /api/events/stream
```

Provides an SSE message for every event accepted by the current middleware
process. The browser uses each message as a signal to refresh its alert list.

### Dashboard

```text
http://localhost:8000
```

The dashboard accepts a tenant ID, lists current alerts, and refreshes when an
SSE event arrives.

Odoo is available at:

```text
http://localhost:8069
```

## 11. Configuration and Operation

### Start the environment

```bash
docker compose up -d --build
```

### Configure a non-default development secret

Both Odoo and middleware must receive the same value:

```bash
export ERP_BRIDGE_WEBHOOK_SECRET='replace-with-a-random-development-secret'
docker compose up -d --build --force-recreate odoo middleware
```

If the environment variable is absent, Compose uses
`development-only-change-me`. That fallback must not be used outside local R&D.

Odoo also supports these `ir.config_parameter` keys, which take precedence over
environment variables:

```text
my_erp_bridge.webhook_url
my_erp_bridge.webhook_secret
```

### Install or upgrade the Odoo addons

```bash
docker compose exec -T odoo odoo \
  -d erp_bridge_lab \
  -i erp_bridge_demo,my_erp_bridge \
  --stop-after-init \
  --db_host=db --db_port=5432 --db_user=odoo --db_password=odoo --no-http
```

Use `-u` instead of `-i` to upgrade already installed addons.

### Check services

```bash
docker compose ps
curl --fail http://localhost:8000/
curl --fail http://localhost:8069/web/database/selector
```

### Inspect Odoo outbox state

```bash
docker compose exec -T db psql -U odoo -d erp_bridge_lab -c \
  "SELECT state, COUNT(*) FROM event_outbox GROUP BY state ORDER BY state;"
```

### Inspect middleware events and alerts

The current prototype stores middleware tables in the PostgreSQL `postgres`
database:

```bash
docker compose exec -T db psql -U odoo -d postgres -c \
  "SELECT event_type, COUNT(*) FROM bridge_event GROUP BY event_type ORDER BY event_type;"

docker compose exec -T db psql -U odoo -d postgres -c \
  "SELECT rule_code, severity, COUNT(*) FROM bridge_alert GROUP BY rule_code, severity ORDER BY rule_code;"
```

## 12. Verified State on 2026-09-09

The running `erp_bridge_lab` environment was validated with these results:

- Odoo, PostgreSQL, and middleware services running.
- Both Odoo addons installed and upgradeable without registry or view errors.
- Eight executed registry rows: seven alert scenarios plus one clean baseline.
- All seven required milestone event types observed.
- 46 Odoo outbox records in `sent` state.
- Zero unsent outbox records.
- 46 middleware events with 46 distinct tenant/event identities.
- Alerts generated from all seven implemented rule codes.
- Six planned operational users plus the deliberate role-conflict user active.
- Replaying an already delivered outbox event left the middleware event count
  unchanged, proving receiver deduplication.
- Compose configuration, Odoo HTTP, middleware HTTP, and editor diagnostics
  passed final checks.

## 13. Prototype Boundaries and Production Work

This is a validated local R&D implementation, not a production deployment.

### Security

- Replace the fallback webhook secret and move secrets to a managed secret
  store.
- Use HTTPS between Odoo and middleware outside the Docker development network.
- Authenticate and authorize alert and SSE endpoints; the current tenant query
  parameter is not an authorization boundary.
- Replace sanitized bank values with keyed hashes or tokens when equality is the
  only required operation.
- Define data minimization, retention, and redaction policies for payloads.

### Reliability

- Recover `processing` outbox rows after worker death. The current dispatcher
  retries delivery failures but does not lease or automatically reclaim an event
  left in `processing` by a process crash.
- Separate event claiming and network calls so row locks are not held during
  slow webhook requests.
- Add dispatcher metrics, structured logging, alerting, and dead-letter tools.
- Add explicit schema migrations instead of startup-only `CREATE TABLE IF NOT
  EXISTS` statements.
- Use a dedicated middleware database and restricted database credentials.
- Add connection and request backpressure plus graceful SSE keepalives.
- Replace in-memory SSE subscriber tracking with a shared pub/sub layer when
  running multiple middleware instances.

### Rule quality

- Move rules and thresholds into versioned definitions with effective dates.
- Improve duplicate-vendor matching with normalized/fuzzy names and addresses.
- Extend duplicate-invoice matching with invoice reference, line fingerprints,
  configurable time windows, and payment evidence.
- Implement the complete timing semantics for missing GRN rules.
- Record alert status transitions, decisions, assignees, comments, and audit
  history.
- Add false-positive controls and baseline/reference data management.

### Testing and maintainability

- Add automated Odoo transaction tests for every lifecycle hook.
- Add middleware unit tests for signatures, freshness, deduplication, tenant
  isolation, and every rule branch.
- Add integration tests that start the stack, generate scenarios, dispatch
  events, and assert expected alerts.
- Split middleware persistence, authentication, rules, API, and UI out of the
  current single `main.py` prototype module as those components grow.

## 14. Extension Path

The next implementation stage should preserve the existing contract:

1. Harden the outbox claim/recovery model.
2. Introduce migrations and a dedicated middleware database.
3. Add automated tests around the verified seven-event/seven-rule path.
4. Add authenticated tenant and user identities to read APIs and SSE.
5. Add alert workflow and audit history.
6. Add idempotent command records and supported Odoo API/custom endpoint calls.
7. Expand to scheduled, historical, and synthetic controls only after the
   lifecycle and cross-record foundation is operationally reliable.