{
    "name": "Vestigium ERP Bridge",
    "version": "18.0.1.0.0",
    "category": "Technical",
    "summary": "Durable, authenticated ERP business event outbox.",
    "depends": ["contacts", "purchase", "stock", "account"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "views/event_outbox_views.xml",
    ],
    "installable": True,
    "application": False,
    "license": "Other proprietary",
}