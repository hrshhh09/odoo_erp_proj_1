from odoo import models

from .event_outbox import enqueue_event


class StockQuant(models.Model):
    _inherit = "stock.quant"

    def _erp_bridge_payload(self):
        self.ensure_one()
        book_quantity = self.quantity
        counted_quantity = self.inventory_quantity
        difference_quantity = counted_quantity - book_quantity
        standard_price = self.product_id.standard_price
        return {
            "quant_id": self.id,
            "product_id": self.product_id.id,
            "product_name": self.product_id.display_name,
            "default_code": self.product_id.default_code,
            "location_id": self.location_id.id,
            "location_name": self.location_id.complete_name,
            "book_quantity": book_quantity,
            "counted_quantity": counted_quantity,
            "difference_quantity": difference_quantity,
            "standard_price": standard_price,
            "write_down_value": difference_quantity * standard_price,
        }

    def _inventory_adjustment_snapshot(self):
        self.ensure_one()
        return self._erp_bridge_payload()

    def action_apply_inventory(self):
        pending = []
        for quant in self:
            snapshot = quant._inventory_adjustment_snapshot()
            if snapshot["difference_quantity"]:
                pending.append((quant, snapshot))
        result = super().action_apply_inventory()
        for quant, snapshot in pending:
            enqueue_event(
                quant,
                "inventory.adjustment.applied",
                ["inventory_quantity"],
                values=snapshot,
            )
        return result
