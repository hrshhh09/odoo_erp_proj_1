from odoo import api, models

from .event_outbox import enqueue_event


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _erp_bridge_payload(self):
        self.ensure_one()
        return {
            "name": self.name,
            "ref": self.ref,
            "supplier_rank": self.supplier_rank,
            "street": self.street,
            "city": self.city,
            "zip": self.zip,
            "country_id": self.country_id.id,
            "phone": self.phone,
            "email": self.email,
            "vat": self.vat,
            "company_registry": self.company_registry,
            "bank_tokens": [bank.sanitized_acc_number for bank in self.bank_ids],
        }

    @api.model_create_multi
    def create(self, values_list):
        partners = super().create(values_list)
        for partner in partners.filtered("supplier_rank"):
            enqueue_event(partner, "vendor.created", values=partner._erp_bridge_payload())
        return partners

    def write(self, values):
        vendor_records = self.filtered("supplier_rank")
        result = super().write(values)
        for partner in vendor_records | self.filtered("supplier_rank"):
            enqueue_event(partner, "vendor.updated", values.keys())
        return result


class ResPartnerBank(models.Model):
    _inherit = "res.partner.bank"

    @api.model_create_multi
    def create(self, values_list):
        accounts = super().create(values_list)
        for partner in accounts.partner_id.filtered("supplier_rank"):
            enqueue_event(partner, "vendor.updated", ["bank_ids"])
        return accounts

    def write(self, values):
        partners = self.partner_id.filtered("supplier_rank")
        result = super().write(values)
        for partner in partners | self.partner_id.filtered("supplier_rank"):
            enqueue_event(partner, "vendor.updated", ["bank_ids"])
        return result