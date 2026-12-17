# The `collect_fees` endpoint let any logged-in user write paid_amount and
# outstanding_amount on any Fees record. It was removed; nobody may call it.

import frappe
from frappe.tests.utils import FrappeTestCase

from education.education.test_utils import (
    create_academic_term,
    create_academic_year,
    create_fee_category,
    create_program,
    create_program_enrollment,
    create_student,
)

COLLECT_FEES = "education.education.api.collect_fees"
STUDENT_USER = "collect-fees-student@example.com"
ACCOUNTS_USER = "collect-fees-accounts@example.com"
# execute_cmd throws ValidationError for a method it cannot find, and
# PermissionError for one that is not whitelisted or not allowed for the verb.
REFUSALS = (frappe.ValidationError, frappe.PermissionError)


def make_user(email, roles):
    if frappe.db.exists("User", email):
        frappe.delete_doc("User", email, force=True)
    user = frappe.get_doc(
        {
            "doctype": "User",
            "email": email,
            "first_name": email.split("@")[0],
            "send_welcome_email": 0,
            "roles": [{"role": role} for role in roles],
        }
    )
    user.insert(ignore_permissions=True)
    return user


class TestCollectFeesRemoved(FrappeTestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, "Administrator")
        create_academic_year()
        create_academic_term("2023-04-01", "2023-09-30")
        create_program()
        create_fee_category()
        student = create_student(student_email_id=STUDENT_USER)
        enrollment = create_program_enrollment(student.name)
        self.fees = frappe.get_doc(
            {
                "doctype": "Fees",
                "student": student.name,
                "program_enrollment": enrollment.name,
                "due_date": frappe.utils.nowdate(),
                "components": [{"fees_category": "Tuition Fee", "amount": 1000}],
            }
        )
        # Fees.fee_structure is mandatory, but a Fees that links a Fee Structure
        # cannot be saved on this base: it fetches Fee Structure.income_account,
        # which does not exist. The record is not under test, so skip the link.
        self.fees.insert(ignore_permissions=True, ignore_mandatory=True)
        self.before = self.fee_amounts()
        self.assertEqual(self.before.outstanding_amount, 1000)
        self.assertEqual(frappe.get_roles(STUDENT_USER).count("Student"), 1)
        make_user(ACCOUNTS_USER, ["Accounts User"])

    def fee_amounts(self):
        return frappe.db.get_value(
            "Fees", self.fees.name, ["grand_total", "outstanding_amount"], as_dict=True
        )

    def call_as_web_request(self, user):
        frappe.set_user(user)
        frappe.local.form_dict = frappe._dict(fees=self.fees.name, amt="1000")
        frappe.local.request = frappe._dict(method="POST")
        try:
            with self.assertRaises(REFUSALS):
                frappe.handler.execute_cmd(COLLECT_FEES)
        finally:
            del frappe.local.request
            frappe.set_user("Administrator")
        self.assertEqual(self.fee_amounts(), self.before)

    def test_student_cannot_collect_fees(self):
        self.call_as_web_request(STUDENT_USER)

    def test_accounts_user_cannot_collect_fees(self):
        self.call_as_web_request(ACCOUNTS_USER)

    def test_administrator_cannot_collect_fees(self):
        self.call_as_web_request("Administrator")

    def test_endpoint_is_gone_from_api_module(self):
        import education.education.api as api

        self.assertFalse(hasattr(api, "collect_fees"))
