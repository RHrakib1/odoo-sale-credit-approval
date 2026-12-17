from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class SaleOrder(models.Model):
    """Extend sale.order with credit limit check and approval workflow."""

    _inherit = 'sale.order'

    state = fields.Selection(
        selection_add=[
            ('waiting_approval', 'Waiting Approval'),
            ('sale',),
        ],
        ondelete={'waiting_approval': 'set default'},
    )
    company_currency_id = fields.Many2one(
        comodel_name='res.currency',
        related='company_id.currency_id',
        string='Company Currency',
        readonly=True,
    )
    partner_current_due = fields.Monetary(
        string='Current Due',
        compute='_compute_credit_exposure',
        currency_field='company_currency_id',
    )
    partner_credit_limit = fields.Monetary(
        string='Credit Limit',
        related='partner_id.custom_credit_limit',
        currency_field='company_currency_id',
        readonly=True,
    )
    uninvoiced_order_amount = fields.Monetary(
        string='Uninvoiced Orders',
        compute='_compute_uninvoiced_order_amount',
        currency_field='company_currency_id',
        help='Remaining unposted tax-inclusive total of other confirmed Sales Orders for this customer.',
    )
    projected_due = fields.Monetary(
        string='Projected Due',
        compute='_compute_credit_exposure',
        currency_field='company_currency_id',
    )
    credit_exceeded_amount = fields.Monetary(
        string='Credit Exceeded By',
        compute='_compute_credit_exposure',
        currency_field='company_currency_id',
    )
    is_credit_exceeded = fields.Boolean(
        string='Credit Limit Exceeded',
        compute='_compute_credit_exposure',
    )
    approved_by = fields.Many2one(
        comodel_name='res.users',
        string='Approved By',
        readonly=True,
        copy=False,
        tracking=True,
    )
    approval_date = fields.Datetime(
        string='Approval Date',
        readonly=True,
        copy=False,
        tracking=True,
    )
    last_rejection_reason = fields.Text(
        string='Last Rejection Reason',
        readonly=True,
        copy=False,
    )
    rejected_by = fields.Many2one(
        comodel_name='res.users',
        string='Rejected By',
        readonly=True,
        copy=False,
    )
    rejected_date = fields.Datetime(
        string='Rejected Date',
        readonly=True,
        copy=False,
    )
    last_rejected_exposure = fields.Monetary(
        string='Last Rejected Exposure',
        currency_field='company_currency_id',
        readonly=True,
        copy=False,
    )

    def _convert_to_company_currency(self, amount, src_currency, company, conv_date):
        """Convert an amount from src_currency to company currency when currencies differ."""
        company_currency = company.currency_id
        if src_currency and company_currency and src_currency != company_currency:
            return src_currency._convert(
                amount,
                company_currency,
                company,
                conv_date or fields.Date.context_today(self),
            )
        return amount

    def _get_order_amount_company_currency(self):
        """Return tax-inclusive amount_total converted to company currency."""
        self.ensure_one()
        company = self.company_id or self.env.company
        order_currency = self.currency_id or company.currency_id
        conversion_date = self.date_order.date() if self.date_order else fields.Date.context_today(self)
        return self._convert_to_company_currency(
            self.amount_total,
            order_currency,
            company,
            conversion_date,
        )

    def _get_posted_net_invoiced_company_currency(self):
        """Return net posted invoice total (out_invoice - out_refund) in company currency."""
        self.ensure_one()
        company = self.company_id or self.env.company
        company_currency = company.currency_id
        posted_moves = self.invoice_ids.filtered(
            lambda inv: inv.state == 'posted' and inv.move_type in ('out_invoice', 'out_refund')
        )
        posted_net = 0.0
        for move in posted_moves:
            sign = 1.0 if move.move_type == 'out_invoice' else -1.0
            if move.company_currency_id == company_currency and move.amount_total_signed:
                # amount_total_signed is already in company currency (+ for out_invoice, - for out_refund)
                move_amount_cc = abs(move.amount_total_signed)
            else:
                move_date = move.invoice_date or move.date or fields.Date.context_today(self)
                move_amount_cc = self._convert_to_company_currency(
                    move.amount_total,
                    move.currency_id or company_currency,
                    company,
                    move_date,
                )
            posted_net += sign * move_amount_cc
        return posted_net

    @api.depends('partner_id', 'company_id', 'currency_id', 'order_line.price_total', 'state')
    def _compute_uninvoiced_order_amount(self):
        """Sum remaining unposted tax-inclusive amounts of other confirmed orders for the commercial partner."""
        for order in self:
            if not order.partner_id:
                order.uninvoiced_order_amount = 0.0
                continue

            company = order.company_id or self.env.company
            commercial_partner = order.partner_id.commercial_partner_id
            domain = [
                ('state', '=', 'sale'),
                ('company_id', '=', company.id),
                ('partner_id.commercial_partner_id', '=', commercial_partner.id),
            ]
            existing_id = order._origin.id if order._origin else (
                order.id if isinstance(order.id, int) else False
            )
            if existing_id:
                domain.append(('id', '!=', existing_id))

            other_confirmed_orders = self.env['sale.order'].sudo().search(domain)
            total_uninvoiced = 0.0
            for other_order in other_confirmed_orders:
                order_total_cc = other_order._get_order_amount_company_currency()
                posted_net_cc = other_order._get_posted_net_invoiced_company_currency()
                total_uninvoiced += max(0.0, order_total_cc - posted_net_cc)
            order.uninvoiced_order_amount = total_uninvoiced

    @api.depends(
        'partner_id',
        'partner_id.credit',
        'partner_id.enable_credit_limit',
        'partner_id.custom_credit_limit',
        'uninvoiced_order_amount',
        'amount_total',
        'currency_id',
        'company_id',
        'date_order',
    )
    def _compute_credit_exposure(self):
        for order in self:
            company = order.company_id or self.env.company
            partner = order.partner_id.sudo() if order.partner_id else False
            commercial_partner = partner.with_company(company).commercial_partner_id if partner else False
            current_due = commercial_partner.credit if commercial_partner else 0.0
            order.partner_current_due = current_due

            order_total_company = order._get_order_amount_company_currency() if order.amount_total else 0.0
            projected = current_due + order.uninvoiced_order_amount + order_total_company
            order.projected_due = projected

            credit_limit = partner.custom_credit_limit if partner else 0.0
            exceeded = bool(partner and partner.enable_credit_limit and projected > credit_limit)
            order.is_credit_exceeded = exceeded
            order.credit_exceeded_amount = (
                max(0.0, projected - credit_limit)
                if (partner and partner.enable_credit_limit)
                else 0.0
            )

    def _is_credit_limit_exceeded(self):
        """Return True when the customer has credit limit enabled and total exposure exceeds it."""
        self.ensure_one()
        return self.is_credit_exceeded

    def _clear_rejection_info(self):
        """Clear stored rejection metadata once approved or confirmed within limit."""
        self.write({
            'last_rejection_reason': False,
            'rejected_by': False,
            'rejected_date': False,
            'last_rejected_exposure': 0.0,
        })

    def _confirmation_error_message(self):
        """Allow confirming orders in 'waiting_approval' once approved_by is recorded."""
        self.ensure_one()
        if self.state == 'waiting_approval' and self.approved_by:
            if any(
                not line.display_type
                and not line.is_downpayment
                and not line.product_id
                for line in self.order_line
            ):
                return _("Some order lines are missing a product, you need to correct them before going further.")
            return False
        return super()._confirmation_error_message()

    def action_confirm(self):
        """Hold orders exceeding customer credit limit in 'waiting_approval' unless already approved."""
        orders_needing_approval = self.env['sale.order']
        orders_to_confirm = self.env['sale.order']

        for order in self:
            if order._is_credit_limit_exceeded() and not order.approved_by:
                orders_needing_approval |= order
            else:
                orders_to_confirm |= order

        for order in orders_needing_approval:
            error_msg = order._confirmation_error_message()
            if error_msg:
                raise UserError(error_msg)

            resubmitted_same_or_higher = bool(
                order.last_rejection_reason
                and order.company_currency_id.compare_amounts(
                    order.projected_due, order.last_rejected_exposure
                ) >= 0
            )

            order.write({'state': 'waiting_approval'})
            order.message_post(
                body=_(
                    "Order placed on Credit Approval hold. "
                    "Current Due (%(due).2f) + Uninvoiced Orders (%(uninvoiced).2f) "
                    "+ Order Total (%(total).2f) = Projected Due (%(projected).2f) "
                    "exceeds Credit Limit (%(limit).2f).",
                    due=order.partner_current_due,
                    uninvoiced=order.uninvoiced_order_amount,
                    total=order._get_order_amount_company_currency(),
                    projected=order.projected_due,
                    limit=order.partner_credit_limit,
                ),
                subtype_xmlid='mail.mt_note',
            )
            if resubmitted_same_or_higher:
                order.message_post(
                    body=_(
                        "Order re-submitted for approval with unchanged or higher exposure "
                        "than the previous rejection."
                    ),
                    subtype_xmlid='mail.mt_note',
                )

        if orders_to_confirm:
            orders_to_confirm._clear_rejection_info()
            return super(SaleOrder, orders_to_confirm).action_confirm()
        return True

    def action_approve_credit(self):
        """Approve credit for orders waiting approval and confirm them."""
        if not self.env.user.has_group('sale_credit_approval.group_sale_credit_approver'):
            raise AccessError(_("Only Sales Credit Approvers can approve credit limit exceptions."))

        for order in self:
            if order.state != 'waiting_approval':
                raise UserError(_("Only orders in 'Waiting Approval' state can be credit approved."))
            order.write({
                'approved_by': self.env.user.id,
                'approval_date': fields.Datetime.now(),
            })
            order._clear_rejection_info()
            order.message_post(
                body=_("Credit limit exception approved by %s.", self.env.user.name),
                subtype_xmlid='mail.mt_note',
            )
        return super().action_confirm()

    def action_open_reject_wizard(self):
        """Open the credit rejection wizard for the selected order."""
        self.ensure_one()
        if not self.env.user.has_group('sale_credit_approval.group_sale_credit_approver'):
            raise AccessError(_("Only Sales Credit Approvers can reject credit limit requests."))
        if self.state != 'waiting_approval':
            raise UserError(_("Only orders in 'Waiting Approval' state can be rejected."))

        return {
            'name': _('Reject Credit Approval'),
            'type': 'ir.actions.act_window',
            'res_model': 'sale.credit.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_sale_order_id': self.id},
        }

    def action_draft(self):
        """Clear prior credit approval metadata when resetting a quotation to draft."""
        res = super().action_draft()
        self.write({
            'approved_by': False,
            'approval_date': False,
        })
        return res
