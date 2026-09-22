from odoo import fields, models

from .event_outbox import enqueue_event


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def _erp_bridge_payload(self):
        self.ensure_one()
        return {
            "name": self.name,
            "partner_id": self.partner_id.id,
            "amount": self.amount,
            "currency": self.currency_id.name,
            "payment_type": self.payment_type,
            "state": self.state,
            "date": fields.Date.to_string(self.date),
        }

    def action_post(self):
        previously_posted = self.filtered(lambda payment: payment.state in ("in_process", "paid"))
        result = super().action_post()
        for payment in (self - previously_posted).filtered(
            lambda item: item.payment_type == "outbound" and item.state in ("in_process", "paid")
        ):
            enqueue_event(payment, "payment.posted", ["state"])
        return result