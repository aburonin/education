import frappe

from education.education.api import get_guardians_for_user
from education.education.doctype.student.student import _is_portal_only_user


def _get_customers_for_portal_user(user: str) -> list[str]:
    """Customers of the Students the user is (Student role) or is guardian of (Guardian role).

    get_all is used on purpose: this lookup is the permission rule itself,
    so it must not depend on the user's own permissions on Student.
    """
    student_names = set(frappe.get_all("Student", filters={"user": user}, pluck="name"))

    guardians = get_guardians_for_user(user)
    if guardians:
        student_names.update(
            frappe.get_all(
                "Student Guardian",
                filters={"parenttype": "Student", "guardian": ["in", guardians]},
                pluck="parent",
            )
        )

    if not student_names:
        return []

    return frappe.get_all(
        "Student",
        filters={"name": ["in", list(student_names)], "customer": ["is", "set"]},
        pluck="customer",
    )


def has_permission(doc, ptype=None, user=None, debug=False):
    """Restrict Student and Guardian users to the invoices of their own / their wards' customer."""
    user = user or frappe.session.user
    if not _is_portal_only_user(user, "Sales Invoice"):
        return True

    customer = doc.get("customer")
    if not customer:
        return False

    return customer in _get_customers_for_portal_user(user)


def get_permission_query_conditions(user=None, doctype=None):
    user = user or frappe.session.user
    if not _is_portal_only_user(user, "Sales Invoice"):
        return ""

    customers = _get_customers_for_portal_user(user)
    if not customers:
        return "1=0"

    customer_list = ", ".join(frappe.db.escape(c) for c in customers)
    return f"`tabSales Invoice`.`customer` in ({customer_list})"
