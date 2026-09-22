from odoo import api, fields, models

from .event_outbox import enqueue_event


class AccountMove(models.Model):
    _inherit = "account.move"

    def _erp_bridge_payload(self):
        self.ensure_one()
        purchase_orders = self.invoice_line_ids.purchase_line_id.order_id
        receipts = purchase_orders.picking_ids.filtered(lambda picking: picking.state == "done")
        return {
            "name": self.name,
            "ref": self.ref,
            "partner_id": self.partner_id.id,
            "invoice_date": fields.Date.to_string(self.invoice_date),
            "invoice_origin": self.invoice_origin,
            "amount_total": self.amount_total,
            "currency": self.currency_id.name,
            "state": self.state,
            "payment_state": self.payment_state,
            "purchase_order_ids": purchase_orders.ids,
            "receipt_ids": receipts.ids,
            "lines": [
                {
                    "product_id": line.product_id.id,
                    "quantity": line.quantity,
                    "price_unit": line.price_unit,
                    "po_price_unit": line.purchase_line_id.price_unit,
                }
                for line in self.invoice_line_ids.filtered(lambda item: item.display_type == "product")
            ],
        }

    @api.model_create_multi
    def create(self, values_list):
        moves = super().create(values_list)
        for move in moves.filtered(lambda item: item.move_type == "in_invoice"):
            enqueue_event(move, "vendor_bill.created", values=move._erp_bridge_payload())
        return moves

    def write(self, values):
        prior = {move.id: (move.state, move.payment_state) for move in self}
        result = super().write(values)
        for payment_move in self.filtered(
            lambda item: item.origin_payment_id.payment_type == "outbound"
            and prior[item.id][0] != "posted"
            and item.state == "posted"
        ):
            enqueue_event(payment_move.origin_payment_id, "payment.posted", ["state"])
        for move in self.filtered(lambda item: item.move_type == "in_invoice"):
            old_state, old_payment_state = prior[move.id]
            if old_state != "posted" and move.state == "posted":
                enqueue_event(move, "vendor_bill.posted", values.keys())
            elif old_payment_state != move.payment_state:
                enqueue_event(move, "vendor_bill.payment_state_changed", values.keys())
        return result