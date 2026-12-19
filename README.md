# odoo-sale-credit-approval
# Sales Credit Limit Approval (`sale_credit_approval`)

A production-ready Odoo 19 Community Edition module that enforces per-customer credit limits during Sales Order confirmation, holding orders that exceed configured limits in a dedicated **Waiting Approval** state until reviewed by an authorized **Sales Credit Approver**.

---

## Key Features

- **Customer Credit Configuration (`res.partner`)**
  - Adds **Enable Credit Limit** (`enable_credit_limit`) and **Custom Credit Limit** (`custom_credit_limit`) under the **Sales & Purchase** tab on the customer form without colliding with Odoo's native `credit_limit` field.

- **Real-Time Tax-Inclusive & Multi-Currency Credit Exposure (`sale.order`)**
  - Computes total customer exposure in company currency (`company_currency_id`):
    $$\text{Projected Due} = \text{Current Due} + \text{Uninvoiced Orders} + \text{Order Total (Tax-Inclusive)}$$
  - **Current Due (`partner_current_due`)**: Reads live posted receivable balance (`commercial_partner_id.credit`) scoped to the order's company.
  - **Uninvoiced Orders (`uninvoiced_order_amount`)**: Sums remaining unposted tax-inclusive totals of other confirmed (`state == 'sale'`) Sales Orders for the same commercial partner (`order_total - posted_net_invoiced`, where `posted_net_invoiced` nets posted `out_invoice` minus `out_refund`), clamped at `>= 0.0`.
  - **Prevents Double-Counting**:
    - *No invoice / Draft invoice*: Confirmed order stays counted in **Uninvoiced Orders**.
    - *Posted (unpaid) invoice*: Subtracted from **Uninvoiced Orders** and reflected in **Current Due**.
    - *Posted & Paid invoice*: Both **Current Due** and **Uninvoiced Orders** exclude it.
  - Converts foreign-currency order totals (`amount_total`) and invoices safely via `currency_id._convert(...)` / `amount_total_signed`.

- **Approval Workflow & Pre-Confirmation Alerts**
  - Adds `waiting_approval` (**Waiting Approval**) to `sale.order.state` and highlights it in the statusbar and `<list>` view.
  - Displays a yellow `alert-warning` banner on `draft`/`sent` orders when `is_credit_exceeded` is True (and no active rejection banner is shown), along with **Credit Limit**, **Current Due**, **Uninvoiced Orders**, **Projected Due**, and **Credit Exceeded By**.
  - Overrides `action_confirm()`: holds orders exceeding `custom_credit_limit` in `waiting_approval` and posts a detailed breakdown note to the chatter instead of confirming.
  - **Approve Credit** (`action_approve_credit()`) records `approved_by` and `approval_date`, clears prior rejection metadata, logs approval in chatter, and confirms the order.

- **Rejection Wizard & Re-Submission UX (`sale.credit.reject.wizard`)**
  - **Reject Credit** opens a modal wizard (`TransientModel`) requiring a rejection reason.
  - Confirming rejection stores `last_rejection_reason`, `rejected_by`, `rejected_date`, and `last_rejected_exposure`, resets the order to `draft`, and posts the reason to the chatter.
  - Displays a red `alert-danger` banner at the top of the `sale.order` `<sheet>` in `draft` state showing who rejected the order, when, and why.
  - Allows re-submission after rejection and posts an extra chatter warning if the re-submitted `projected_due` is unchanged or higher than `last_rejected_exposure`.

- **Role-Based Access Control**
  - Defines `Sales Credit Approver` (`group_sale_credit_approver`) under `res.groups.privilege` (`base.module_category_sales`), automatically implied for **Sales Manager** (`sales_team.group_sale_manager`).
  - Strictly restricts **Approve Credit**, **Reject Credit**, and `sale.credit.reject.wizard` (`ir.model.access.csv`) to `Sales Credit Approver`.

- **QWeb PDF Report (`Credit Approval Summary`)**
  - Printable PDF report on `sale.order` summarizing Customer, Order Status, Credit Limit Enabled, Customer Credit Limit, Current Due, Uninvoiced Orders, Order Total (Tax Included), Projected Due, Credit Exceeded By (when exceeded), and Approver details.

---

## Workflow Diagram

```mermaid
flowchart TD
    A["Quotation (Draft / Sent)"] -->|"Salesperson clicks Confirm"| B{"Credit Limit Exceeded?"}
    B -->|"No (or already approved)"| C["Sales Order Confirmed (sale)"]
    B -->|"Yes (Projected Due > Credit Limit)"| D["Waiting Approval (waiting_approval) + Chatter Log"]
    D -->|"Approver clicks Approve Credit"| E["Set approved_by & approval_date -> Confirmed (sale)"]
    D -->|"Approver clicks Reject Credit"| F["Rejection Wizard (Required Reason)"]
    F -->|"Confirm Reject"| G["Back to Draft + Red Alert Banner + Chatter Note"]
    G -->|"Edit & Re-submit Confirm"| B
```

---

## Tech Stack

- **ERP Platform:** Odoo 19 Community Edition (`sale_management`, `account`, `mail`)
- **Language & ORM:** Python 3, Odoo ORM (`models.Model`, `models.TransientModel`, `@api.depends`)
- **Views & Reports:** Odoo 19 XML (`<list>`, `<form>`, inline `invisible`), QWeb PDF (`ir.actions.report`)
- **Security:** `res.groups.privilege`, `res.groups` (`implied_by_ids`), `ir.model.access.csv`
- **Database:** PostgreSQL

---

## Configuration & Usage

### 1. Install Module
Place `sale_credit_approval` in your custom addons directory and install it:
```bash
python3 odoo19/odoo-bin --addons-path="odoo19/addons,custom-addons" -d <your_db> -i sale_credit_approval --stop-after-init --no-http
```

### 2. Configure Security Permissions
- Users with **Sales / Administrator** (`sales_team.group_sale_manager`) inherit **Sales Credit Approver** automatically.
- To grant approval rights to another user without full Sales Manager access, assign **Sales Credit Approver** (`Credit Approval`) on their user record under **Settings → Users & Companies → Users**.

### 3. Enable Credit Limit on a Customer
1. Open **Sales → Orders → Customers** and select a customer.
2. Under **Sales & Purchase → Sales**, enable **Enable Credit Limit** and set **Custom Credit Limit**.

### 4. Confirm, Approve, Reject & Print
1. Create a Quotation for the customer. If `Current Due + Uninvoiced Orders + Order Total > Custom Credit Limit`, a yellow warning banner and **Credit Exceeded By** amount appear.
2. Clicking **Confirm** moves the order to **Waiting Approval** and logs the exposure breakdown in the chatter.
3. A **Sales Credit Approver** can:
   - Click **Approve Credit** to authorize and confirm the Sales Order.
   - Click **Reject Credit**, enter a reason in the popup wizard, and return the quotation to **Draft** with a prominent red rejection banner.
4. Use **Print → Credit Approval Summary** on any order to generate the PDF summary report.

---

## Engineering Challenges Solved

- **Avoiding Double-Counting Across Order-to-Cash Stages:** Standard `partner.credit` only tracks posted accounting entries, missing confirmed uninvoiced orders. Computing `uninvoiced_order_amount` by subtracting strictly `state == 'posted'` net invoices (`out_invoice - out_refund`) from other confirmed (`state == 'sale'`) orders ensures seamless handoff from uninvoiced order → draft invoice → posted invoice → paid invoice without double-counting.
- **Confirming from Custom `waiting_approval` State:** Core Odoo `sale.order._confirmation_error_message()` rejects confirmation unless `state in {'draft', 'sent'}`. Overriding `_confirmation_error_message()` permits `super().action_confirm()` inside `action_approve_credit()` only when `state == 'waiting_approval'` and `approved_by` is recorded.
- **Multi-Currency & Access-Safe Calculations:** Salespeople without accounting permissions can still trigger credit checks safely because `partner.credit`, `commercial_partner_id`, and cross-order lookups use `.sudo()`, with foreign-currency amounts converted to `company_currency_id`.
- **Odoo 19 Compliance:** Uses `res.groups.privilege` + `implied_by_ids` (replacing deprecated `category_id` on `res.groups`), `<list>` views instead of `<tree>`, and inline `invisible="..."` expressions instead of legacy `attrs`/`states`.

---

## Screenshots

> Add demo screenshots here (e.g., `docs/screenshots/credit_warning.png`, `docs/screenshots/rejection_banner.png`, `docs/screenshots/pdf_summary.png`):
>
> - Customer Form with **Enable Credit Limit** and **Custom Credit Limit**
> - Sales Order in **Waiting Approval** with **Approve Credit** / **Reject Credit** buttons and exposure breakdown
> - Rejected Quotation displaying the red rejection alert banner and chatter log
> - **Credit Approval Summary** QWeb PDF output
