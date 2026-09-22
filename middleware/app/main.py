import asyncio
import hashlib
import hmac
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from psycopg_pool import AsyncConnectionPool


DATABASE_URL = os.environ["DATABASE_URL"]
WEBHOOK_SECRET = os.environ["ERP_BRIDGE_WEBHOOK_SECRET"]
pool = AsyncConnectionPool(DATABASE_URL, min_size=1, max_size=10, open=False)
subscribers: set[asyncio.Queue] = set()


SCHEMA = """
CREATE TABLE IF NOT EXISTS bridge_event (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    model TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, event_id)
);
CREATE TABLE IF NOT EXISTS bridge_projection (
    tenant_id TEXT NOT NULL,
    model TEXT NOT NULL,
    record_id INTEGER NOT NULL,
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, model, record_id)
);
CREATE TABLE IF NOT EXISTS bridge_alert (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    rule_code TEXT NOT NULL,
    rule_version TEXT NOT NULL DEFAULT '1.0',
    severity TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    title TEXT NOT NULL,
    event_id TEXT NOT NULL,
    evidence JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (tenant_id, rule_code, event_id)
);
"""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await pool.open()
    async with pool.connection() as connection:
        await connection.execute(SCHEMA)
        await connection.commit()
    yield
    await pool.close()


app = FastAPI(title="Vestigium Event Gateway", lifespan=lifespan)


def verify_signature(body: bytes, timestamp: str, signature: str) -> None:
    try:
        sent_at = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as error:
        raise HTTPException(401, "Invalid event timestamp") from error
    if abs((datetime.now(timezone.utc) - sent_at).total_seconds()) > 300:
        raise HTTPException(401, "Expired event timestamp")
    expected = hmac.new(
        WEBHOOK_SECRET.encode(), timestamp.encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(401, "Invalid signature")


async def create_alert(connection, event, rule_code, severity, title, evidence):
    await connection.execute(
        """INSERT INTO bridge_alert
               (tenant_id, rule_code, severity, title, event_id, evidence)
           VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (tenant_id, rule_code, event_id) DO NOTHING""",
        (
            event["tenant_id"],
            rule_code,
            severity,
            title,
            event["event_id"],
            json.dumps(evidence),
        ),
    )


async def related_receipt_for_product(connection, tenant_id, product_id):
    if not product_id:
        return None
    cursor = await connection.execute(
        """SELECT payload FROM bridge_event
            WHERE tenant_id=%s AND event_type='receipt.validated'
            ORDER BY id DESC""",
        (tenant_id,),
    )
    for (payload,) in await cursor.fetchall():
        if isinstance(payload, str):
            payload = json.loads(payload)
        record = payload.get("record") or {}
        for move in record.get("moves") or []:
            if move.get("product_id") == product_id:
                return {
                    "picking_id": payload.get("record_id"),
                    "picking_name": record.get("name"),
                    "received_quantity": move.get("received_quantity"),
                    "validated_by": (payload.get("actor") or {}).get("login"),
                }
    return None


async def evaluate_rules(connection, event, previous):
    record = event.get("record", {})
    event_type = event["event_type"]
    if event_type in ("vendor.created", "vendor.updated"):
        candidates = await connection.execute(
            """SELECT record_id, data FROM bridge_projection
                WHERE tenant_id=%s AND model='res.partner' AND record_id<>%s""",
            (event["tenant_id"], event["record_id"]),
        )
        for candidate_id, candidate in await candidates.fetchall():
            matching = [
                key
                for key in ("vat", "company_registry", "phone", "email")
                if record.get(key) and record.get(key) == candidate.get(key)
            ]
            if set(record.get("bank_tokens", [])) & set(candidate.get("bank_tokens", [])):
                matching.append("bank_account")
            if matching:
                await create_alert(
                    connection,
                    event,
                    "ALERT-09-DUPLICATE-VENDOR",
                    "critical",
                    "Potential related or duplicate vendor",
                    {"matching_fields": matching, "related_partner_id": candidate_id},
                )
                break
        if previous and previous.get("bank_tokens") != record.get("bank_tokens"):
            await create_alert(
                connection,
                event,
                "ALERT-22-BANK-CHANGE",
                "critical",
                "Vendor bank account changed",
                {"before": previous.get("bank_tokens", []), "after": record.get("bank_tokens", [])},
            )

    if event_type == "vendor_bill.posted":
        if record.get("purchase_order_ids") and not record.get("receipt_ids"):
            await create_alert(connection, event, "ALERT-11-MISSING-GRN", "high", "Invoice has no matching receipt", record)
        if any(
            line.get("po_price_unit")
            and line.get("price_unit", 0) > line["po_price_unit"] * 1.05
            for line in record.get("lines", [])
        ):
            await create_alert(connection, event, "ALERT-12-PRICE-VARIANCE", "high", "Invoice price exceeds PO tolerance", record)
        duplicate = await connection.execute(
            """SELECT record_id FROM bridge_projection
                WHERE tenant_id=%s AND model='account.move' AND record_id<>%s
                  AND (data->>'partner_id')::int=%s
                  AND (data->>'amount_total')::numeric=%s
                  AND data->>'invoice_date'=%s LIMIT 1""",
            (
                event["tenant_id"], event["record_id"], record.get("partner_id"),
                record.get("amount_total"), str(record.get("invoice_date")),
            ),
        )
        duplicate_row = await duplicate.fetchone()
        if duplicate_row:
            await create_alert(connection, event, "ALERT-18-DUPLICATE-INVOICE", "critical", "Potential duplicate vendor invoice", {"matching_bill_id": duplicate_row[0], **record})
        if not record.get("purchase_order_ids") and record.get("amount_total", 0) > 500000:
            await create_alert(connection, event, "ALERT-19-FICTITIOUS-INVOICE", "high", "High-value invoice has no purchase order", record)

    if event_type == "inventory.adjustment.applied":
        book_quantity = float(record.get("book_quantity") or 0)
        counted_quantity = float(record.get("counted_quantity") or 0)
        if book_quantity > 0:
            variance_pct = (counted_quantity - book_quantity) / book_quantity
            if variance_pct <= -0.02:
                related_receipt = await related_receipt_for_product(
                    connection, event["tenant_id"], record.get("product_id")
                )
                await create_alert(
                    connection,
                    event,
                    "ALERT-01-INVENTORY-VARIANCE",
                    "critical",
                    "Inventory shortage exceeds 2% threshold",
                    {
                        "product_id": record.get("product_id"),
                        "product_name": record.get("product_name"),
                        "location_name": record.get("location_name"),
                        "book_quantity": book_quantity,
                        "counted_quantity": counted_quantity,
                        "difference_quantity": record.get("difference_quantity"),
                        "variance_pct": variance_pct,
                        "write_down_value": record.get("write_down_value"),
                        "counted_by": (event.get("actor") or {}).get("login"),
                        "related_receipt": related_receipt,
                    },
                )

    if event_type == "user.roles_updated":
        names = " ".join(record.get("group_names", [])).lower()
        if "purchase" in names and ("account" in names or "invoic" in names):
            await create_alert(connection, event, "ALERT-29-ROLE-CONFLICT", "critical", "User has incompatible purchasing and accounting roles", record)


@app.post("/webhooks/odoo", status_code=202)
async def receive_event(
    request: Request,
    x_odoo_tenant: str = Header(),
    x_event_id: str = Header(),
    x_event_timestamp: str = Header(),
    x_hmac_signature: str = Header(),
):
    body = await request.body()
    verify_signature(body, x_event_timestamp, x_hmac_signature)
    event = json.loads(body)
    if event.get("tenant_id") != x_odoo_tenant or event.get("event_id") != x_event_id:
        raise HTTPException(400, "Event headers do not match body")
    async with pool.connection() as connection:
        inserted = await connection.execute(
            """INSERT INTO bridge_event
                   (tenant_id, event_id, event_type, model, record_id, occurred_at, payload)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (tenant_id, event_id) DO NOTHING RETURNING id""",
            (
                event["tenant_id"], event["event_id"], event["event_type"], event["model"],
                event["record_id"], event["occurred_at"], json.dumps(event),
            ),
        )
        if not await inserted.fetchone():
            return {"status": "duplicate"}
        previous_cursor = await connection.execute(
            "SELECT data FROM bridge_projection WHERE tenant_id=%s AND model=%s AND record_id=%s",
            (event["tenant_id"], event["model"], event["record_id"]),
        )
        previous_row = await previous_cursor.fetchone()
        previous = previous_row[0] if previous_row else None
        await evaluate_rules(connection, event, previous)
        await connection.execute(
            """INSERT INTO bridge_projection (tenant_id, model, record_id, data)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (tenant_id, model, record_id)
               DO UPDATE SET data=EXCLUDED.data, updated_at=NOW()""",
            (event["tenant_id"], event["model"], event["record_id"], json.dumps(event.get("record", {}))),
        )
        await connection.commit()
    for queue in subscribers:
        queue.put_nowait(event)
    return {"status": "accepted"}


@app.get("/api/alerts")
async def list_alerts(tenant_id: str):
    async with pool.connection() as connection:
        cursor = await connection.execute(
            """SELECT id, rule_code, severity, status, title, event_id, evidence, created_at
                 FROM bridge_alert WHERE tenant_id=%s ORDER BY id DESC LIMIT 100""",
            (tenant_id,),
        )
        return [
            dict(zip(("id", "rule_code", "severity", "status", "title", "event_id", "evidence", "created_at"), row))
            for row in await cursor.fetchall()
        ]


@app.get("/api/events/stream")
async def event_stream():
    queue = asyncio.Queue()
    subscribers.add(queue)

    async def generate():
        try:
            while True:
                event = await queue.get()
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            subscribers.discard(queue)

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return """<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'>
<title>Vestigium Alerts</title><style>
:root{font-family:Georgia,serif;color:#18201c;background:#edf0ea}body{margin:0}header{padding:24px 5vw;background:#173f35;color:white;display:flex;justify-content:space-between;align-items:end}h1{margin:0;font-size:30px;letter-spacing:0}main{max-width:1100px;margin:32px auto;padding:0 20px}.bar{display:flex;gap:10px;margin-bottom:20px}input,button{font:inherit;padding:10px;border:1px solid #8b968f;border-radius:4px}input{flex:1}button{background:#d94b32;color:white;border:0}.alert{background:white;border-left:5px solid #d94b32;padding:16px;margin:10px 0;border-radius:4px}.meta{font:13px monospace;color:#5a655f}.empty{padding:40px 0;color:#68716c}@media(max-width:600px){header{align-items:start;flex-direction:column;gap:8px}.bar{flex-direction:column}}
</style></head><body><header><h1>Vestigium</h1><span>ERP control alerts</span></header><main><div class='bar'><input id='tenant' value='company-1' aria-label='Tenant ID'><button onclick='load()'>Refresh</button></div><div id='alerts' class='empty'>Loading alerts...</div></main><script>
async function load(){const t=document.querySelector('#tenant').value;const a=await fetch('/api/alerts?tenant_id='+encodeURIComponent(t)).then(r=>r.json());document.querySelector('#alerts').innerHTML=a.length?a.map(x=>`<article class="alert"><strong>${x.title}</strong><div class="meta">${x.rule_code} · ${x.severity.toUpperCase()} · ${x.event_id}</div></article>`).join(''):'<div class="empty">No alerts for this tenant.</div>'}new EventSource('/api/events/stream').onmessage=load;load();
</script></body></html>"""