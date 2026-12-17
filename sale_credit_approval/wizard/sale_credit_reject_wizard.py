from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError


class SaleCreditRejectWizard(models.TransientModel):
    """Wizard to reject a Sales Order waiting for credit approval with a reason."""

    _name = 'sale.credit.reject.wizard'
    _description = 'Sales Credit Rejection Wizard'

    sale_order_id = fields.Many2one(
        comodel_name='sale.order',
        string='Sales Order',
        required=True,
        readonly=True,
    )
    reason = fields.Text(
        string='Rejection Reason',
        required=True,
    )

    def action_confirm_reject(self):
        """Record rejection metadata, return order to draft, post to chatter, and close."""
        self.ensure_one()
        if not self.env.user.has_group('sale_credit_approval.group_sale_credit_approver'):
            raise AccessError(_("Only Sales Credit Approvers can reject credit limit requests."))

        order = self.sale_order_id
        if order.state != 'waiting_approval':
            raise UserError(_("Only orders in 'Waiting Approval' state can be rejected."))

        order.write({
            'last_rejection_reason': self.reason,
            'rejected_by': self.env.user.id,
            'rejected_date': fields.Datetime.now(),
            'last_rejected_exposure': order.projected_due,
        })
        order.write({
            'state': 'draft',
            'approved_by': False,
            'approval_date': False,
        })
        order.message_post(
            body=_(
                "Credit approval rejected by %(user)s. Reason: %(reason)s",
                user=self.env.user.name,
                reason=self.reason,
            ),
            subtype_xmlid='mail.mt_note',
        )
        return {'type': 'ir.actions.act_window_close'}
