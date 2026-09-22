from odoo import Command, fields, models


class GenerateDemoData(models.TransientModel):
    _name = "erp.bridge.demo.data"
    _description = "Demo data generator for alert scenarios"

    def prepare_live_fictitious_invoice(self):
        """Open a prefilled draft bill so the presenter only needs to post it."""
        self.ensure_one()
        vendor = self.env["res.partner"].search(
            [("ref", "=", "ERP-DEMO-VENDOR-APEX")], limit=1
        )
        product = self.env["product.product"].search(
            [("default_code", "=", "ERP-DEMO-MOTOR")], limit=1
        )
        if not vendor or not product:
            self._prepare_master_data()
            vendor = self.env["res.partner"].search(
                [("ref", "=", "ERP-DEMO-VENDOR-APEX")], limit=1
            )
            product = self.env["product.product"].search(
                [("default_code", "=", "ERP-DEMO-MOTOR")], limit=1
            )

        marker = fields.Datetime.now().strftime("LIVE-DEMO-A19-%Y%m%d-%H%M%S")
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": vendor.id,
                "invoice_date": fields.Date.context_today(self),
                "ref": marker,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "quantity": 10,
                            "price_unit": 60000,
                        }
                    )
                ],
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": "Live Demo: High-Value Bill Without PO",
            "res_model": "account.move",
            "res_id": bill.id,
            "view_mode": "form",
            "target": "current",
        }

    def _upsert_scenario(self, code, name, alert_number, description, expected_result, records):
        source_record_ids = ",".join(
            f"{record._name}:{record.id}" for record in records if record
        )
        values = {
            "code": code,
            "name": name,
            "alert_number": alert_number,
            "description": description,
            "expected_result": expected_result,
            "status": "executed",
            "source_record_ids": source_record_ids,
        }
        scenario = self.env["demo.scenario"].search([("code", "=", code)], limit=1)
        scenario.write(values) if scenario else self.env["demo.scenario"].create(values)

    def _upsert_vendor(self, reference, name, **extra_values):
        values = {
            "name": name,
            "ref": reference,
            "company_id": self.env.company.id,
            "supplier_rank": 1,
            "is_company": True,
            **extra_values,
        }
        vendor = self.env["res.partner"].search([("ref", "=", reference)], limit=1)
        if vendor:
            vendor.write(values)
            return vendor
        return self.env["res.partner"].create(values)

    def _upsert_product(self, internal_reference, name, uom):
        product = self.env["product.product"].search(
            [("default_code", "=", internal_reference)], limit=1
        )
        values = {
            "name": name,
            "default_code": internal_reference,
            "is_storable": True,
            "uom_id": uom.id,
            "uom_po_id": uom.id,
            "purchase_ok": True,
        }
        if product:
            product.write(values)
            return product
        return self.env["product.product"].create(values)

    def _get_or_create_purchase_order(self, marker, vendor, product, quantity, price):
        purchase_order = self.env["purchase.order"].search(
            [("partner_ref", "=", marker)], limit=1
        )
        if purchase_order:
            return purchase_order
        purchase_order = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "partner_ref": marker,
                "order_line": [
                    Command.create(
                        {
                            "product_id": product.id,
                            "name": product.display_name,
                            "product_qty": quantity,
                            "product_uom": product.uom_po_id.id,
                            "price_unit": price,
                            "date_planned": fields.Datetime.now(),
                        }
                    )
                ],
            }
        )
        purchase_order.button_confirm()
        return purchase_order

    def _validate_receipt(self, purchase_order):
        receipt = purchase_order.picking_ids.filtered(
            lambda picking: picking.picking_type_id.code == "incoming"
            and picking.state != "cancel"
        )[:1]
        if receipt and receipt.state != "done":
            for move in receipt.move_ids_without_package:
                move.quantity = move.product_uom_qty
            result = receipt.button_validate()
            if isinstance(result, dict) and result.get("res_model") == "stock.immediate.transfer":
                wizard = self.env[result["res_model"]].browse(result["res_id"])
                wizard.process()
        return receipt

    def _get_or_create_bill(self, marker, vendor, product, quantity, price, purchase_line=None):
        bill = self.env["account.move"].search(
            [("move_type", "=", "in_invoice"), ("ref", "=", marker)], limit=1
        )
        if bill:
            if purchase_line and not bill.invoice_origin:
                bill.invoice_origin = purchase_line.order_id.name
            return bill
        line_values = {
            "product_id": product.id,
            "name": product.display_name,
            "quantity": quantity,
            "price_unit": price,
        }
        if purchase_line:
            line_values["purchase_line_id"] = purchase_line.id
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": vendor.id,
                "invoice_date": fields.Date.context_today(self),
                "ref": marker,
                "invoice_origin": purchase_line.order_id.name if purchase_line else False,
                "invoice_line_ids": [Command.create(line_values)],
            }
        )
        bill.action_post()
        return bill

    def _pay_bill(self, bill):
        if bill.payment_state == "paid":
            return self.env["account.payment"]
        bank_journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", bill.company_id.id)], limit=1
        )
        payment_register = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids
        ).create(
            {
                "payment_date": fields.Date.context_today(self),
                "journal_id": bank_journal.id,
            }
        )
        return payment_register._create_payments()

    def _apply_counted_quantity(self, product, counted_quantity):
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", self.env.company.id)], limit=1
        )
        quant = self.env["stock.quant"].search(
            [
                ("product_id", "=", product.id),
                ("location_id", "=", warehouse.lot_stock_id.id),
            ],
            limit=1,
        )
        if not quant:
            quant = self.env["stock.quant"].create(
                {
                    "product_id": product.id,
                    "location_id": warehouse.lot_stock_id.id,
                    "inventory_quantity": counted_quantity,
                }
            )
            quant.action_apply_inventory()
            return quant
        if quant.quantity == counted_quantity:
            return quant
        quant.inventory_quantity = counted_quantity
        quant.action_apply_inventory()
        return quant

    def _prepare_master_data(self):
        company = self.env.company
        company.write(
            {
                "name": "Nova Components India Pvt Ltd",
                "currency_id": self.env.ref("base.INR").id,
                "fiscalyear_last_day": 31,
                "fiscalyear_last_month": "3",
            }
        )
        company.partner_id.write({"tz": "Asia/Kolkata"})

        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", company.id)], limit=1
        )
        for location_name in (
            "Raw Materials",
            "Production",
            "Finished Goods",
            "Scrap",
            "Rejected",
        ):
            location = self.env["stock.location"].search(
                [
                    ("name", "=", location_name),
                    ("location_id", "=", warehouse.view_location_id.id),
                    ("company_id", "=", company.id),
                ],
                limit=1,
            )
            if not location:
                self.env["stock.location"].create(
                    {
                        "name": location_name,
                        "location_id": warehouse.view_location_id.id,
                        "company_id": company.id,
                        "usage": "internal",
                    }
                )

        unit = self.env.ref("uom.product_uom_unit")
        kilogram = self.env.ref("uom.product_uom_kgm")
        products = {
            "steel": self._upsert_product("ERP-DEMO-STEEL-2MM", "Steel Sheet 2mm", kilogram),
            "copper": self._upsert_product("ERP-DEMO-COPPER-WIRE", "Copper Wire", kilogram),
            "bearing": self._upsert_product("ERP-DEMO-BEARING", "Industrial Bearing", unit),
            "motor": self._upsert_product("ERP-DEMO-MOTOR", "Finished Motor Unit", unit),
            "headphones": self._upsert_product(
                "ERP-DEMO-A01-HEADPHONES", "Pro Noise-Cancelling Headphones", unit
            ),
            "scrap_steel": self._upsert_product("ERP-DEMO-SCRAP-STEEL", "Scrap Steel", kilogram),
            "scrap_copper": self._upsert_product("ERP-DEMO-SCRAP-COPPER", "Scrap Copper", kilogram),
        }
        products["headphones"].write({"list_price": 250, "standard_price": 100})
        vendors = {
            "steel": self._upsert_vendor("ERP-DEMO-VENDOR-STEEL", "ABC Steel Suppliers Pvt Ltd"),
            "bearing": self._upsert_vendor("ERP-DEMO-VENDOR-BEARING", "Maharashtra Bearings Ltd"),
            "copper": self._upsert_vendor("ERP-DEMO-VENDOR-COPPER", "CopperLine Industries"),
            "spares": self._upsert_vendor("ERP-DEMO-VENDOR-SPARES", "Industrial Spares India"),
            "fictitious": self._upsert_vendor("ERP-DEMO-VENDOR-APEX", "Apex Industrial Traders"),
        }
        for login, name, group_xmlid in (
            ("erp.demo.purchase.officer", "ERP Demo Purchase Officer", "purchase.group_purchase_user"),
            ("erp.demo.warehouse.officer", "ERP Demo Warehouse Officer", "stock.group_stock_user"),
            ("erp.demo.accounts.payable", "ERP Demo Accounts Payable", "account.group_account_invoice"),
            ("erp.demo.purchase.manager", "ERP Demo Purchase Manager", "purchase.group_purchase_manager"),
            ("erp.demo.finance.manager", "ERP Demo Finance Manager", "account.group_account_manager"),
            ("erp.demo.system.admin", "ERP Demo System Admin", "base.group_system"),
        ):
            user = self.env["res.users"].with_context(no_reset_password=True).search(
                [("login", "=", login)], limit=1
            )
            user_values = {
                "name": name,
                "login": login,
                "email": f"{login}@example.com",
                "company_id": company.id,
                "company_ids": [Command.set(company.ids)],
                "groups_id": [Command.link(self.env.ref(group_xmlid).id)],
            }
            if user:
                user.write(user_values)
            else:
                self.env["res.users"].with_context(no_reset_password=True).create(user_values)
        return products, vendors

    def generate_remaining_demo_data(self):
        """Create the clean baseline and controlled data for alerts 1, 11, 12, 18, 19, 22, and 29."""
        self.ensure_one()
        products, vendors = self._prepare_master_data()

        inventory_po = self._get_or_create_purchase_order(
            "ERP-DEMO-A01-PO", vendors["spares"], products["headphones"], 100, 100
        )
        inventory_receipt = self._validate_receipt(inventory_po)
        inventory_quant = self._apply_counted_quantity(products["headphones"], 70)
        self._upsert_scenario(
            "TEST-ALERT-01-INVENTORY-VARIANCE",
            "Inventory Variance Exceeds Threshold",
            1,
            "Receipt of 100 headphones was validated; cycle count applied 70 (-30% vs book quantity).",
            "critical_alert",
            [inventory_po, inventory_receipt, inventory_quant],
        )

        baseline_po = self._get_or_create_purchase_order(
            "ERP-DEMO-BASELINE-PO", vendors["bearing"], products["bearing"], 20, 1500
        )
        baseline_receipt = self._validate_receipt(baseline_po)
        baseline_bill = self._get_or_create_bill(
            "ERP-DEMO-BASELINE-BILL",
            vendors["bearing"],
            products["bearing"],
            20,
            1500,
            baseline_po.order_line[:1],
        )
        baseline_payment = self._pay_bill(baseline_bill)

        missing_grn_po = self._get_or_create_purchase_order(
            "ERP-DEMO-A11-PO", vendors["steel"], products["steel"], 1000, 100
        )
        missing_grn_bill = self._get_or_create_bill(
            "ERP-DEMO-A11-BILL",
            vendors["steel"],
            products["steel"],
            1000,
            100,
            missing_grn_po.order_line[:1],
        )
        self._upsert_scenario(
            "TEST-ALERT-11-MISSING-GRN",
            "Invoice Without Matching Receipt / GRN",
            11,
            "A posted vendor bill linked to a confirmed PO whose receipt remains unvalidated.",
            "high_alert",
            [missing_grn_po, missing_grn_bill, missing_grn_po.picking_ids[:1]],
        )

        variance_po = self._get_or_create_purchase_order(
            "ERP-DEMO-A12-PO", vendors["copper"], products["copper"], 1000, 100
        )
        variance_receipt = self._validate_receipt(variance_po)
        variance_bill = self._get_or_create_bill(
            "ERP-DEMO-A12-BILL",
            vendors["copper"],
            products["copper"],
            1000,
            112,
            variance_po.order_line[:1],
        )
        self._upsert_scenario(
            "TEST-ALERT-12-PRICE-VARIANCE",
            "Invoice Price Variance Beyond Threshold",
            12,
            "PO unit price is INR 100 and the posted bill unit price is INR 112 (12% variance).",
            "high_alert",
            [variance_po, variance_receipt, variance_bill],
        )

        duplicate_records = []
        duplicate_bills = self.env["account.move"]
        for index, marker in enumerate(
            ("ERP-DEMO-A18-INVOICE-A", "ERP-DEMO-A18-INVOICE-B"), start=1
        ):
            duplicate_po = self._get_or_create_purchase_order(
                f"ERP-DEMO-A18-PO-{index}",
                vendors["spares"],
                products["bearing"],
                10,
                5000,
            )
            duplicate_receipt = self._validate_receipt(duplicate_po)
            duplicate_bill = self._get_or_create_bill(
                marker,
                vendors["spares"],
                products["bearing"],
                10,
                5000,
                duplicate_po.order_line[:1],
            )
            duplicate_bills |= duplicate_bill
            duplicate_records.extend([duplicate_po, duplicate_receipt, duplicate_bill])
        self._upsert_scenario(
            "TEST-ALERT-18-DUPLICATE-INVOICE",
            "Duplicate Invoice / Payment",
            18,
            "Two posted bills for the same vendor, amount, product, and date use separate test references.",
            "critical_alert",
            duplicate_records,
        )

        fictitious_bill = self._get_or_create_bill(
            "ERP-DEMO-A19-NO-PO",
            vendors["fictitious"],
            products["motor"],
            10,
            60000,
        )
        self._upsert_scenario(
            "TEST-ALERT-19-FICTITIOUS-INVOICE",
            "Potential Fictitious Invoice",
            19,
            "A posted INR 600,000 vendor bill has no supporting PO or receipt.",
            "high_alert",
            [fictitious_bill],
        )

        bank_change_po = self._get_or_create_purchase_order(
            "ERP-DEMO-A22-PO", vendors["copper"], products["copper"], 100, 800
        )
        bank_change_receipt = self._validate_receipt(bank_change_po)
        bank_change_bill = self._get_or_create_bill(
            "ERP-DEMO-A22-BILL",
            vendors["copper"],
            products["copper"],
            100,
            800,
            bank_change_po.order_line[:1],
        )
        bank_account = vendors["copper"].bank_ids[:1]
        if not bank_account:
            bank_account = self.env["res.partner.bank"].create(
                {"partner_id": vendors["copper"].id, "acc_number": "ERP220000000001"}
            )
        if bank_account.acc_number == "ERP220000000001":
            bank_account.acc_number = "ERP229999999999"
        self._upsert_scenario(
            "TEST-ALERT-22-BANK-CHANGE",
            "Vendor Bank Account Change",
            22,
            "The vendor bank account was changed after its vendor bill was created and posted.",
            "critical_alert",
            [vendors["copper"], bank_account, bank_change_po, bank_change_receipt, bank_change_bill],
        )

        conflict_user = self.env["res.users"].with_context(no_reset_password=True).search(
            [("login", "=", "erp.demo.role.conflict")], limit=1
        )
        conflict_groups = self.env.ref("purchase.group_purchase_manager") | self.env.ref(
            "account.group_account_manager"
        )
        if conflict_user:
            conflict_user.write({"groups_id": [Command.link(group.id) for group in conflict_groups]})
        else:
            conflict_user = self.env["res.users"].with_context(no_reset_password=True).create(
                {
                    "name": "ERP Demo Role Conflict User",
                    "login": "erp.demo.role.conflict",
                    "email": "erp.demo.role.conflict@example.com",
                    "company_id": self.env.company.id,
                    "company_ids": [Command.set(self.env.company.ids)],
                    "groups_id": [Command.link(group.id) for group in conflict_groups],
                }
            )
        self._upsert_scenario(
            "TEST-ALERT-29-ROLE-CONFLICT",
            "User With Incompatible Roles",
            29,
            "One internal user has both Purchase Manager and Accounting Administrator access.",
            "critical_alert",
            [conflict_user],
        )

        self._upsert_scenario(
            "ERP-DEMO-CLEAN-BASELINE",
            "Clean Purchase-to-Pay Baseline",
            0,
            "A normal PO, completed receipt, posted vendor bill, and payment for comparison.",
            "no_alert",
            [baseline_po, baseline_receipt, baseline_bill, baseline_payment],
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Remaining ERP demo data ready",
                "message": "Created or reused the clean baseline and alert scenarios 1, 11, 12, 18, 19, 22, and 29.",
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    def generate_alert9_duplicate_vendor(self):
        """Create or refresh synthetic vendors for alert #9."""
        Partner = self.env["res.partner"]
        PartnerBank = self.env["res.partner.bank"]
        DemoScenario = self.env["demo.scenario"]
        company = self.env.company or self.env["res.company"].search([], limit=1)
        india = self.env.ref("base.in")
        maharashtra = self.env["res.country.state"].search(
            [("country_id", "=", india.id), ("code", "=", "MH")], limit=1
        )

        for index in range(1, 3):
            values = {
                "name": f"Normal Vendor {index} Pvt Ltd",
                "ref": f"ERP-DEMO-A09-NORMAL-{index}",
                "company_id": company.id,
                "supplier_rank": 1,
                "is_company": True,
                "street": f"Normal Street {index}",
                "city": "Mumbai",
                "zip": f"40000{index}",
                "state_id": maharashtra.id,
                "country_id": india.id,
                "phone": f"9000000{index}00",
                "email": f"normal{index}@example.com",
            }
            vendor = Partner.search([("ref", "=", values["ref"])], limit=1)
            vendor.write(values) if vendor else Partner.create(values)

        shared_attrs = {
            "company_id": company.id,
            "is_company": True,
            "supplier_rank": 1,
            "street": "Plot 18, MIDC Andheri East",
            "city": "Mumbai",
            "zip": "400093",
            "state_id": maharashtra.id,
            "country_id": india.id,
            "phone": "9000000011",
            "email": "suspicious@example.com",
            "vat": "27AAPFU0939F1ZV",
            "company_registry": "AAPFU0939F",
        }
        duplicate_vendors = Partner.browse()
        for reference, name in (
            ("ERP-DEMO-A09-DUPLICATE-A", "ABC Steel Suppliers Pvt Ltd"),
            ("ERP-DEMO-A09-DUPLICATE-B", "ABC Steels Pvt Ltd"),
        ):
            values = dict(shared_attrs, ref=reference, name=name)
            vendor = Partner.search([("ref", "=", reference)], limit=1)
            if vendor:
                vendor.write(values)
            else:
                vendor = Partner.create(values)
            duplicate_vendors |= vendor

            bank_values = {
                "acc_number": "123456789012",
                "partner_id": vendor.id,
                "allow_out_payment": True,
            }
            bank = PartnerBank.search(
                [
                    ("partner_id", "=", vendor.id),
                    ("acc_number", "=", bank_values["acc_number"]),
                ],
                limit=1,
            )
            if not bank:
                PartnerBank.create(bank_values)

        partner_ids = ",".join(str(partner.id) for partner in duplicate_vendors)
        scenario_values = {
            "code": "TEST-ALERT-09-DUPLICATE-VENDOR",
            "name": "Duplicate / Related Vendor (ABC Steel)",
            "alert_number": 9,
            "description": (
                "Two vendors with highly similar names and identical address, "
                "phone, email, GST, PAN, and bank account (synthetic test data)."
            ),
            "expected_result": "critical_or_high_alert",
            "status": "executed",
            "source_record_ids": f"res.partner:{partner_ids}",
        }
        scenario = DemoScenario.search(
            [("code", "=", scenario_values["code"])], limit=1
        )
        if scenario:
            scenario.write(scenario_values)
        else:
            DemoScenario.create(scenario_values)

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Alert #9 dummy data ready",
                "message": "Created or refreshed 2 normal and 2 duplicate vendors.",
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }