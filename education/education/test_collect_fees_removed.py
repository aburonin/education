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
# frappe.handler.execute_cmd refuses a missing method with exactly
# frappe.ValidationError ("Failed to get method ...") and a method that is not
# whitelisted with exactly frappe.PermissionError ("... is not whitelisted").
# Any other exception (a DB error, a subclass) means the endpoint ran.
REFUSALS = (
    (frappe.ValidationError, "Failed to get method"),
    (frappe.PermissionError, "not whitelisted"),
)
# The old endpoint wrote these columns. Fees has neither on a stock schema, so
# the old code failed with a DB error before writing. A site that added them
# (Custom Fields) was really exposed: a Student turned outstanding 1000 into -1000.
# The test adds them temporarily so that the red run shows that harm.
EXTRA_FEES_FIELDS = ("paid_amount", "total_amount")


def make_user(email: str, roles: list[str]) -> "frappe.model.document.Document":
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
    user.insert(ignore_permissions=True)  # test fixture setup
    return user


class TestCollectFeesRemoved(FrappeTestCase):
    def setUp(self) -> None:
        # Registered first, so its cleanup runs last, after the rollback.
        self.add_temporary_fees_fields()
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
        self.fees.insert(ignore_permissions=True, ignore_mandatory=True)  # test fixture setup
        self.before = self.fee_amounts()
        self.assertEqual(self.before.outstanding_amount, 1000)
        self.assertEqual(frappe.get_roles(STUDENT_USER).count("Student"), 1)
        make_user(ACCOUNTS_USER, ["Accounts User"])

    def add_temporary_fees_fields(self) -> None:
        # Custom Field insert runs DDL, which commits; delete the fields in cleanup.
        created = []
        for fieldname in EXTRA_FEES_FIELDS:
            if not frappe.db.exists("Custom Field", {"dt": "Fees", "fieldname": fieldname}):
                frappe.get_doc(
                    {
                        "doctype": "Custom Field",
                        "dt": "Fees",
                        "fieldname": fieldname,
                        "fieldtype": "Currency",
                        "label": fieldname,
                    }
                ).insert(ignore_permissions=True)  # test fixture setup
                created.append(fieldname)
        self.addCleanup(self.remove_temporary_fees_fields, created)

    def remove_temporary_fees_fields(self, fieldnames: list[str]) -> None:
        for fieldname in fieldnames:
            frappe.delete_doc("Custom Field", f"Fees-{fieldname}", force=True)
        frappe.db.commit()
        frappe.clear_cache(doctype="Fees")

    def fee_amounts(self) -> frappe._dict:
        fields = ["grand_total", "outstanding_amount", *EXTRA_FEES_FIELDS]
        return frappe.db.get_value("Fees", self.fees.name, fields, as_dict=True)

    def call_as_web_request(self, user: str) -> None:
        frappe.set_user(user)
        frappe.local.form_dict = frappe._dict(fees=self.fees.name, amt="1000")
        frappe.local.request = frappe._dict(method="POST")
        refusal = None
        try:
            frappe.handler.execute_cmd(COLLECT_FEES)
        except Exception as exc:
            refusal = exc
        finally:
            del frappe.local.request
            frappe.set_user("Administrator")
        # Amounts first: if the endpoint is back, this shows what it wrote.
        self.assertEqual(self.fee_amounts(), self.before)
        self.assertIsNotNone(refusal, "collect_fees ran and was not refused")
        self.assertTrue(
            any(type(refusal) is kind and text in str(refusal) for kind, text in REFUSALS),
            f"not the refusal from execute_cmd: {type(refusal).__name__}: {refusal}",
        )

    def test_student_cannot_collect_fees(self) -> None:
        self.call_as_web_request(STUDENT_USER)

    def test_accounts_user_cannot_collect_fees(self) -> None:
        self.call_as_web_request(ACCOUNTS_USER)

    def test_administrator_cannot_collect_fees(self) -> None:
        self.call_as_web_request("Administrator")

    def test_endpoint_is_gone_from_api_module(self) -> None:
        import education.education.api as api

        self.assertFalse(hasattr(api, "collect_fees"))
