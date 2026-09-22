# Vestigium Functional Demo and Presenter Script

## 1. Demo Objective

This demo shows how Vestigium monitors business activity in Odoo and raises
control alerts without replacing Odoo as the ERP system.

The audience should leave with three ideas:

1. Users continue to perform normal work in Odoo.
2. Vestigium observes committed ERP events and evaluates cross-record controls.
3. A relevant alert appears on the Vestigium dashboard with its rule, severity,
   and source event.

The main live story is **Alert 19: Potential Fictitious Invoice**. The other
implemented controls are shown as prepared scenarios and existing alerts.

## 2. What the Audience Will See

Keep these two browser tabs open side by side or in adjacent tabs:

- **Odoo:** `http://localhost:8069`
- **Vestigium Alerts:** `http://localhost:8000`

The Odoo screen represents the system where operational users create vendors,
purchase orders, receipts, bills, payments, and user access. The Vestigium
screen represents independent continuous monitoring.

The functional flow is:

```text
Business action in Odoo
  -> Odoo transaction is committed
  -> A durable event is queued
  -> Event is delivered to Vestigium
  -> Vestigium correlates the event with prior records
  -> A control alert appears on the dashboard
```

Delivery is asynchronous. The normal wait is a few seconds, but the scheduled
dispatcher can take up to approximately one minute.

## 3. Presenter Preparation

Complete these checks before the audience joins:

1. Start the environment with `docker compose up -d`.
2. Confirm that Odoo loads at `http://localhost:8069`.
3. Confirm that Vestigium Alerts loads at `http://localhost:8000`.
4. Leave the dashboard Tenant ID as `company-1`.
5. In Odoo, open **ERP Bridge Demo > Generate Demo Data**.
6. Use **Generate Alert #9** and **Generate Remaining Data** only when the
   prepared scenarios need to be created or refreshed.
7. Click **Prepare Live Alert #19** before the presentation and leave the
   resulting draft bill open.
8. Check that the draft bill shows:
   - Vendor: `Apex Industrial Traders`
   - Product: `Finished Motor Unit`
   - Quantity: `10`
   - Unit price: `INR 60,000`
   - Untaxed amount: `INR 600,000`
   - No purchase order selected in **Auto-Complete**

Do not confirm the bill during preparation. Creating the draft records a
`vendor_bill.created` event, but Alert 19 is evaluated only when the bill is
posted.

## 4. Recommended 12-15 Minute Demo

### Step 1: Set the business context (1 minute)

Show the Odoo draft bill.

**Say:**

> Nova Components uses Odoo for its normal purchase-to-pay process. Vestigium
> does not ask the finance team to use a second ERP and does not write directly
> into Odoo's database. It continuously observes selected business events and
> evaluates controls outside the transaction system.

### Step 2: Explain the normal process (1 minute)

Describe the expected purchase-to-pay chain:

```text
Purchase Order -> Goods Receipt / GRN -> Vendor Bill -> Payment
```

**Say:**

> A normal bill should be supported by an approved purchase order and a goods
> receipt. The demo data contains a completed clean transaction with all four
> stages. That baseline is expected to produce no alert.

If useful, open **ERP Bridge Demo > Scenario Runs** and point to
`ERP-DEMO-CLEAN-BASELINE`, whose expected result is `no_alert`.

### Step 3: Inspect the suspicious bill (2 minutes)

Return to the prepared Apex Industrial Traders draft bill. Point out:

- It is a vendor bill for a high amount.
- The untaxed value is `INR 600,000` and the displayed total may include tax.
- The **Auto-Complete** purchase-order field is empty.
- There is no related receipt or GRN.
- The bill is still in **Draft**, so no Alert 19 has been evaluated yet.

**Say:**

> This could be a legitimate exception, but it has enough risk indicators to
> require review. It exceeds INR 500,000 and has no supporting purchase order.
> Vestigium should flag it when it becomes an official posted bill, rather than
> blocking the accountant while the bill is merely being prepared.

### Step 4: Trigger the live control (1 minute)

Click **Confirm** on the draft vendor bill. Confirm that its status changes from
**Draft** to **Posted**.

**Say:**

> I am performing an ordinary finance action in Odoo. There is no separate
> Vestigium form and no manual alert submission.

### Step 5: Show the resulting alert (1-2 minutes)

Switch immediately to the Vestigium Alerts tab. Wait for the automatic refresh.
If nothing changes after approximately one minute, click **Refresh**.

Expected alert:

```text
High-value invoice has no purchase order
ALERT-19-FICTITIOUS-INVOICE | HIGH | outbox-<event number>
```

**Say:**

> Vestigium received the posted-bill event, checked the amount and supporting
> purchase records, and raised a high-severity control alert. The event number
> links the alert to the durable source event, giving us traceability for later
> investigation.

Do not say that Vestigium has proven fraud. It has identified a risk condition
that requires review.

### Step 6: Walk through the broader control coverage (5-7 minutes)

Use the existing dashboard alerts and **ERP Bridge Demo > Scenario Runs** to
explain the implemented scenarios below. Spend about 30-45 seconds on each.

| Alert | Functional scenario | Prepared evidence | Expected result |
|---|---|---|---|
| Baseline | Clean purchase-to-pay | PO, completed receipt, posted bill, payment | No alert |
| 09 | Related or duplicate vendor | Similar vendor records share contact, tax, or bank details | Critical alert |
| 11 | Invoice without receipt/GRN | Confirmed PO and posted bill, but receipt remains open | High alert |
| 12 | Invoice price variance | PO price `INR 100`; bill price `INR 112`, above 5% tolerance | High alert |
| 18 | Duplicate invoice | Same vendor, amount, and invoice date occur on another bill | Critical alert |
| 19 | Potential fictitious invoice | Bill above `INR 500,000` with no PO | High alert |
| 22 | Vendor bank-account change | Bank details change after a prior vendor snapshot | Critical alert |
| 29 | Incompatible roles | One user has both purchasing and accounting roles | Critical alert |

Suggested short talk tracks:

**Alert 09:**

> Two suppliers may look separate by name but share identifiers such as GST,
> PAN, phone, email, or bank account. Vestigium correlates vendor master records
> and raises a critical related-party or duplicate-vendor alert.

**Alert 11:**

> A bill linked to a purchase order has been posted before the goods receipt is
> complete. This exposes a three-way-match failure and is raised as high risk.

**Alert 12:**

> The approved PO rate is INR 100 per unit, while the invoice rate is INR 112.
> Because the increase is above the current 5% tolerance, the invoice is
> flagged for overbilling review.

**Alert 18:**

> Vestigium compares the posted bill with prior bills for the same tenant. A
> matching vendor, amount, and invoice date is treated as a potential duplicate.

**Alert 22:**

> A supplier's bank account changed from its previous recorded value. Because
> payee-detail manipulation can divert funds, this is a critical alert.

**Alert 29:**

> The same user has purchasing and accounting capabilities. Vestigium identifies
> the segregation-of-duties conflict so access can be reviewed.

## 5. Important Repeat-Run Behavior

The current local dashboard retains alerts from earlier demonstrations. It is
an audit-style history, not a clean presentation queue, and the current UI does
not provide filtering, acknowledgement, or alert closure.

Repeatedly posting the prepared Alert 19 bill can also raise:

```text
Potential duplicate vendor invoice
ALERT-18-DUPLICATE-INVOICE | CRITICAL
```

This occurs when an earlier Apex Industrial Traders bill has the same amount
and invoice date. If both Alert 18 and Alert 19 appear, explain that one
transaction can breach multiple independent controls:

- Alert 19: high-value bill without a PO.
- Alert 18: matching vendor, amount, and date against a prior bill.

For the cleanest isolated Alert 19 presentation, use a fresh demo database or
ensure there is no earlier same-vendor, same-amount bill on the presentation
date. Changing only the bill reference does not prevent Alert 18 because the
current duplicate rule compares vendor, amount, and date.

## 6. Functional Questions to Anticipate

**Does Vestigium block the Odoo transaction?**

No. The current prototype detects and reports the condition after the business
event is committed. Approval blocking and remediation workflows are not part
of this demo.

**Is every alert proof of fraud?**

No. An alert identifies a control exception or suspicious pattern for human
review.

**Why can the alert take up to one minute?**

Odoo uses a durable asynchronous outbox. This avoids slowing or breaking the
business transaction if the monitoring service is temporarily unavailable.

**What happens if an event is delivered twice?**

Vestigium deduplicates delivery by tenant and event ID. A duplicate technical
delivery does not create another alert for the same rule and event. This is
different from Alert 18, where two ERP bills may represent the same business
transaction.

**Can one event create more than one alert?**

Yes. Rules are evaluated independently, so one posted bill can satisfy both
the fictitious-invoice and duplicate-invoice controls.

**Is the data real?**

No. All names, users, products, transactions, and anomalies in this environment
are controlled fictitious demo data.

## 7. Backup Plan During the Presentation

If the live alert does not appear:

1. Wait up to one minute and click **Refresh** on the dashboard.
2. Keep the posted Odoo bill visible to show that the source action completed.
3. Use an existing `ALERT-19-FICTITIOUS-INVOICE` dashboard entry as the expected
   result and continue the scenario walkthrough.
4. After the presentation, inspect **Vestigium > Event Outbox** in Odoo for a
   `pending`, `retry`, or `failed` event.

Do not troubleshoot containers, logs, or signatures in front of a functional
audience unless the session is explicitly a technical architecture demo.

## 8. Scope Statement

The prototype currently demonstrates one clean baseline and seven controls:
Alerts 09, 11, 12, 18, 19, 22, and 29.

The remaining controls in the wider alert register are roadmap scenarios. Some
require manufacturing history, scheduled aging checks, gate or vehicle data,
employee information, approval workflows, external integrations, or statistical
baselines. They should not be presented as implemented in the current demo.

## 9. Closing Statement

End with:

> This prototype demonstrates the core Vestigium model: business users continue
> working in Odoo, events are captured reliably, and independent controls turn
> ERP activity into timely, traceable alerts. The same pattern can be extended
> to additional controls as the required transaction history and external data
> sources become available.