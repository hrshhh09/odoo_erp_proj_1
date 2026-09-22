from odoo import models

from .event_outbox import enqueue_event


class ResUsers(models.Model):
    _inherit = "res.users"

    def _erp_bridge_payload(self):
        self.ensure_one()
        return {
            "name": self.name,
            "login": self.login,
            "active": self.active,
            "group_ids": self.groups_id.ids,
            "group_names": self.groups_id.mapped("display_name"),
        }

    def write(self, values):
        result = super().write(values)
        if "groups_id" in values:
            for user in self:
                enqueue_event(user, "user.roles_updated", values.keys())
        return result