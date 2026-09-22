from odoo import models

from .event_outbox import enqueue_event


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def _erp_bridge_payload(self):
        self.ensure_one()
        return {
            "name": self.name,
            "partner_id": self.partner_id.id,
            "partner_ref": self.partner_ref,
            "state": self.state,
            "amount_total": self.amount_total,
            "currency": self.currency_id.name,
            "lines": [
                {
                    "product_id": line.product_id.id,
                    "quantity": line.product_qty,
                    "price_unit": line.price_unit,
                }
                for line in self.order_line
            ],
        }

    def write(self, values):
        prior_states = {order.id: order.state for order in self}
        result = super().write(values)
        for order in self.filtered(lambda item: prior_states[item.id] != "purchase" and item.state == "purchase"):
            enqueue_event(order, "purchase_order.confirmed", values.keys())
        return result