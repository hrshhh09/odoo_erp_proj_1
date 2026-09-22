{
    "name": "ERP Bridge Demo Data",
    "version": "18.0.2.0.0",
    "category": "Tools",
    "summary": "Generate deterministic purchasing and alert scenario demo data.",
    "depends": [
        "base",
        "contacts",
        "purchase",
        "stock",
        "account",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/demo_scenario_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
    "license": "Other proprietary",
}