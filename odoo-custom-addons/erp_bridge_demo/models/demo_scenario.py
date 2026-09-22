from odoo import fields, models


class DemoScenario(models.Model):
    _name = "demo.scenario"
    _description = "Demo scenario registry for alert testing"
    _order = "id desc"

    code = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    alert_number = fields.Integer()
    description = fields.Text()
    expected_result = fields.Char()
    status = fields.Selection(
        [
            ("draft", "Draft"),
            ("executed", "Executed"),
            ("failed", "Failed"),
        ],
        default="draft",
    )
    created_at = fields.Datetime(default=fields.Datetime.now)
    source_record_ids = fields.Char(
        help="Comma-separated list like 'res.partner:12,13'"
    )