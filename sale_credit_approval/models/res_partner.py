from odoo import fields, models


class ResPartner(models.Model):
    """Extend res.partner with custom credit limit toggle and threshold."""

    _inherit = 'res.partner'

    enable_credit_limit = fields.Boolean(
        string='Enable Credit Limit',
        help='If enabled, Sales Orders exceeding the custom credit limit require approval.',
    )
    custom_credit_limit = fields.Monetary(
        string='Custom Credit Limit',
        currency_field='currency_id',
        help='Maximum allowed total of current due plus new order amount before approval is required.',
    )
