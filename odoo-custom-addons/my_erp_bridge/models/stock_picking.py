from odoo import models

from .event_outbox import enqueue_event


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _erp_bridge_payload(self):
        self.ensure_one()
        return {
            "name": self.name,
            "origin": self.origin,
            "partner_id": self.partner_id.id,
            "state": self.state,
            "picking_type": self.picking_type_id.code,
            "date_done": str(self.date_done) if self.date_done else False,
            "moves": [
                {
                    "product_id": move.product_id.id,
                    "product_name": move.product_id.display_name,
                    "ordered_quantity": move.product_uom_qty,
                    "received_quantity": move.quantity,
                }
                for move in self.move_ids_without_package
            ],
        }

    def write(self, values):
        prior_states = {picking.id: picking.state for picking in self}
        result = super().write(values)
        for picking in self.filtered(
            lambda item: item.picking_type_id.code == "incoming"
            and prior_states[item.id] != "done"
            and item.state == "done"
        ):
            enqueue_event(picking, "receipt.validated", values.keys())
        return result

    def button_validate(self):
        pending_receipts = self.filtered(
            lambda picking: picking.picking_type_id.code == "incoming"
            and picking.state != "done"
        )
        result = super().button_validate()
        existing_record_ids = self.env["event.outbox"].search(
            [
                ("model", "=", self._name),
                ("record_id", "in", pending_receipts.ids),
                ("event_type", "=", "receipt.validated"),
            ]
        ).mapped("record_id")
        for picking in pending_receipts.filtered(
            lambda item: item.state == "done" and item.id not in existing_record_ids
        ):
            enqueue_event(picking, "receipt.validated", ["state"])
        return result