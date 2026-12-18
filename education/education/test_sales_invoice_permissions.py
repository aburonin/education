import frappe
import frappe.client
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate

from education.education.test_utils import create_student
from education.patches.v15_0.guardian_invoice_permission import (
    execute as apply_guardian_invoice_permission,
)

# Synthetic family data; one family per letter.
FAMILY_EMAILS = {
    "A": {"student": "sa.invoice.iso@example.test", "guardian": "ga.invoice.iso@example.test"},
    "B": {"student": "sb.invoice.iso@example.test", "guardian": "gb.invoice.iso@example.test"},
}
STAFF_EMAIL = "staff.invoice.iso@example.test"
ORPHAN_EMAIL = "orphan.invoice.iso@example.test"


def make_user(email: str, role: str) -> str:
    if frappe.db.exists("User", email):
        frappe.delete_doc("User", email, force=True, ignore_permissions=True)
    user = frappe.get_doc(
        {
            "doctype": "User",
            "email": email,
            "first_name": email.split("@")[0],
            "user_type": "Website User" if role in ("Student", "Guardian") else "System User",
            "send_welcome_email": 0,
            "roles": [],
        }
    ).insert(ignore_permissions=True)
    user.add_roles(role)
    return email


def make_invoice(customer: str) -> str:
    """Submitted one-line invoice; company, accounts and cost centre come from the company defaults."""
    company = frappe.defaults.get_global_default("company") or frappe.get_all(
        "Company", pluck="name", limit=1
    )[0]
    item_code = "Isolation Test Service"
    if not frappe.db.exists("Item", item_code):
        frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": item_code,
                "item_group": "All Item Groups",
                "stock_uom": "Nos",
                "is_stock_item": 0,
            }
        ).insert()
    invoice = frappe.get_doc(
        {
            "doctype": "Sales Invoice",
            "customer": customer,
            "company": company,
            "posting_date": nowdate(),
            "due_date": nowdate(),
            "items": [{"item_code": item_code, "qty": 1, "rate": 1000}],
        }
    )
    invoice.insert()
    invoice.submit()
    return invoice.name


def make_family(letter: str) -> dict:
    emails = FAMILY_EMAILS[letter]
    if not frappe.db.exists("Role", "Guardian"):
        frappe.get_doc({"doctype": "Role", "role_name": "Guardian"}).insert()

    guardian = frappe.get_doc(
        {
            "doctype": "Guardian",
            "guardian_name": f"Guardian {letter} Isolation",
            "email_address": emails["guardian"],
            "mobile_number": "0100000000",
        }
    ).insert()
    student = create_student(
        first_name=f"Student{letter}",
        last_name="Isolation",
        student_email_id=emails["student"],
    )
    student.reload()
    student.append(
        "guardians",
        {"guardian": guardian.name, "guardian_name": guardian.guardian_name, "relation": "Father"},
    )
    student.save()

    student_user = make_user(emails["student"], "Student")
    guardian_user = make_user(emails["guardian"], "Guardian")
    frappe.db.set_value("Student", student.name, "user", student_user)
    frappe.db.set_value("Guardian", guardian.name, "user", guardian_user)

    customer = frappe.db.get_value("Student", student.name, "customer")
    return {
        "student_user": student_user,
        "guardian_user": guardian_user,
        "customer": customer,
        "invoice": make_invoice(customer),
    }


class TestSalesInvoiceIsolation(FrappeTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.family_a = make_family("A")
        self.family_b = make_family("B")
        self.invoice_a = self.family_a["invoice"]
        self.invoice_b = self.family_b["invoice"]
        self.student_a = self.family_a["student_user"]
        self.guardian_a = self.family_a["guardian_user"]
        frappe.clear_cache()

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.clear_cache()

    def list_invoices_as(self, user: str) -> set[str]:
        frappe.set_user(user)
        try:
            return set(frappe.get_list("Sales Invoice", pluck="name"))
        finally:
            frappe.set_user("Administrator")

    def assert_read_refused(self, user: str, name: str):
        frappe.set_user(user)
        try:
            with self.assertRaises(frappe.PermissionError) as ctx:
                frappe.client.get("Sales Invoice", name)
            self.assertIs(type(ctx.exception), frappe.PermissionError)
        finally:
            frappe.set_user("Administrator")

    def assert_print_refused(self, user: str, name: str):
        from frappe.www.printview import get_html_and_style

        frappe.set_user(user)
        try:
            with self.assertRaises(frappe.PermissionError) as ctx:
                get_html_and_style("Sales Invoice", name)
            self.assertIs(type(ctx.exception), frappe.PermissionError)
            with self.assertRaises(frappe.PermissionError) as ctx:
                frappe.get_print("Sales Invoice", name)
            self.assertIs(type(ctx.exception), frappe.PermissionError)
        finally:
            frappe.set_user("Administrator")

    def assert_own_readable_and_printable(self, user: str, name: str):
        frappe.set_user(user)
        try:
            self.assertEqual(frappe.client.get("Sales Invoice", name).name, name)
            self.assertTrue(frappe.get_print("Sales Invoice", name))
        finally:
            frappe.set_user("Administrator")

    def test_student_list_returns_only_own_invoice(self):
        self.assertEqual(self.list_invoices_as(self.student_a), {self.invoice_a})

    def test_student_cannot_get_other_familys_invoice(self):
        self.assert_read_refused(self.student_a, self.invoice_b)
        frappe.set_user(self.student_a)
        self.assertEqual(frappe.client.get("Sales Invoice", self.invoice_a).name, self.invoice_a)

    def test_student_print_of_other_familys_invoice_is_refused(self):
        self.assert_print_refused(self.student_a, self.invoice_b)
        self.assert_own_readable_and_printable(self.student_a, self.invoice_a)

    def test_guardian_isolation_with_invoice_permission_patch(self):
        apply_guardian_invoice_permission()
        frappe.clear_cache()
        self.assertEqual(self.list_invoices_as(self.guardian_a), {self.invoice_a})
        self.assert_read_refused(self.guardian_a, self.invoice_b)
        self.assert_print_refused(self.guardian_a, self.invoice_b)
        self.assert_own_readable_and_printable(self.guardian_a, self.invoice_a)

    def test_portal_user_without_student_or_guardian_sees_no_invoices(self):
        orphan = make_user(ORPHAN_EMAIL, "Student")
        frappe.clear_cache()
        self.assertEqual(self.list_invoices_as(orphan), set())
        self.assert_read_refused(orphan, self.invoice_a)

    def test_staff_still_lists_both_invoices(self):
        staff = make_user(STAFF_EMAIL, "Accounts User")
        frappe.clear_cache()
        self.assertTrue({self.invoice_a, self.invoice_b} <= self.list_invoices_as(staff))

    def test_has_permission_read(self):
        self.assertFalse(
            frappe.has_permission("Sales Invoice", "read", self.invoice_b, user=self.student_a)
        )
        self.assertTrue(
            frappe.has_permission("Sales Invoice", "read", self.invoice_a, user=self.student_a)
        )

    def test_invoice_without_customer_is_not_readable_by_portal_user(self):
        from education.education.sales_invoice_permissions import has_permission

        invoice = frappe.new_doc("Sales Invoice")
        self.assertFalse(has_permission(invoice, "read", self.student_a))
