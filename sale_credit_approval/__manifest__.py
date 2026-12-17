{
    'name': 'Sales Credit Limit Approval',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Credit limit enforcement and manager approval workflow for Sales Orders',
    'description': """
Sales Credit Limit Approval
===========================
Enforces per-customer credit limits when confirming Sales Orders:
- Configurable custom credit limit on Customers (res.partner)
- Holds exceeding Sales Orders in 'Waiting Approval' state instead of confirming
- Dedicated 'Sales Credit Approver' security group (implied for Sales Manager)
- Rejection wizard logging reasons in chatter
- Printable Credit Approval Summary PDF report
    """,
    'author': 'Rakib',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'account', 'mail'],
    'data': [
        'security/sale_credit_security.xml',
        'security/ir.model.access.csv',
        'wizard/sale_credit_reject_wizard_views.xml',
        'views/res_partner_views.xml',
        'views/sale_order_views.xml',
        'report/credit_approval_report.xml',
        'report/credit_approval_report_templates.xml',
    ],
    'installable': True,
    'application': False,
}
