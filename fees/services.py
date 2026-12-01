from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from accounts.models import User
from comms.services import notify, notify_student_and_family
from core.access import guardians_of
from schools.models import Membership, Role, School, Status

from .models import Charge, Payment

ZERO = Decimal("0.00")


def balances(student, school):
    """Per currency: total billed, total paid (confirmed only), balance owed, payments awaiting confirmation."""
    out = defaultdict(lambda: {"charged": ZERO, "paid": ZERO, "pending": ZERO})
    for row in Charge.objects.filter(school=school, student=student, is_cancelled=False).values("currency") \
            .annotate(total=Sum("amount")):
        out[row["currency"]]["charged"] = row["total"]
    for row in Payment.objects.filter(school=school, student=student).exclude(status=Payment.Status.REJECTED) \
            .values("currency", "status").annotate(total=Sum("amount")):
        key = "paid" if row["status"] == Payment.Status.CONFIRMED else "pending"
        out[row["currency"]][key] += row["total"]
    result = []
    for cur in sorted(out):
        d = out[cur]
        result.append({"currency": cur, **d, "balance": d["charged"] - d["paid"]})
    return result


def next_due(student, school, limit=3):
    """What is still open, oldest due date first. Confirmed payments are applied to the oldest charges first,
    per currency (a simple, explainable rule; a school can change it later if it allocates differently)."""
    paid = {b["currency"]: b["paid"] for b in balances(student, school)}
    items = []
    for c in Charge.objects.filter(school=school, student=student, is_cancelled=False).order_by("due_date", "pk"):
        cover = min(paid.get(c.currency, ZERO), c.amount)
        paid[c.currency] = paid.get(c.currency, ZERO) - cover
        remaining = c.amount - cover
        if remaining > 0:
            items.append({"charge": c, "remaining": remaining, "overdue": c.due_date < timezone.localdate()})
    return items[:limit]


def finance_staff(school):
    return User.objects.filter(memberships__school=school, memberships__role__in=[Role.ADMIN, Role.BURSAR],
                               memberships__status=Status.ACTIVE).distinct()


@transaction.atomic
def notify_fees(student, school, kind, text, url):
    """Fee news goes to the family; to the student too only if the school lets students see fees."""
    if school.students_see_fees:
        return notify_student_and_family(student, school, kind, text, url)
    return notify(list(guardians_of(student, school)), school, kind, text, url=url, about_student=student)


def confirm_payment(payment, by):
    """Confirm and give the next receipt number for this school.

    The school row lock serialises receipt numbers; the payment is re-read under the lock so a double
    click, or two people confirming at once, can't issue a second receipt for the same payment."""
    with transaction.atomic():
        School.objects.select_for_update().get(pk=payment.school_id)
        payment.refresh_from_db()
        if payment.status == Payment.Status.CONFIRMED:
            return False
        last = Payment.objects.filter(school_id=payment.school_id).aggregate(m=Max("receipt_no"))["m"] or 0
        payment.status = Payment.Status.CONFIRMED
        payment.receipt_no = last + 1
        payment.confirmed_by, payment.confirmed_at = by, timezone.now()
        payment.rejection_reason = ""
        payment.save()
    notify_fees(payment.student, payment.school, "payment_confirmed",
                f"Payment confirmed: {payment.currency} {payment.amount:,.2f}, receipt {payment.receipt_label}",
                payment.get_absolute_url())
    return True


def reject_payment(payment, by, reason):
    """Only a payment still waiting can be marked as not confirmed (never one that already has a receipt)."""
    with transaction.atomic():
        School.objects.select_for_update().get(pk=payment.school_id)
        payment.refresh_from_db()
        if payment.status != Payment.Status.PENDING:
            return False
        payment.status = Payment.Status.REJECTED
        payment.rejection_reason = reason[:300]
        payment.confirmed_by, payment.confirmed_at = by, timezone.now()
        payment.save()
    people = list(guardians_of(payment.student, payment.school))
    if payment.submitted_by and payment.submitted_by not in people:
        people.append(payment.submitted_by)
    notify(people, payment.school, "payment_rejected",
           f"The school couldn't confirm a payment of {payment.currency} {payment.amount:,.2f}: {reason[:120]}",
           payment.get_absolute_url(), about_student=payment.student)
    return True


def bill_students(students, school, by, **fields):
    """Create the same charge for many students and tell each family."""
    import uuid
    batch = uuid.uuid4()
    created = [Charge(school=school, student=s, created_by=by, batch=batch, **fields) for s in students]
    Charge.objects.bulk_create(created, batch_size=500)
    text = f"New: {fields['title']}, {fields['currency']} {fields['amount']:,.2f}, due {fields['due_date']:%d %b %Y}"
    for s in students:
        notify_fees(s, school, "charge_added", text, f"/fees/students/{s.pk}/")
    return len(created)


def school_students_qs(school):
    return User.objects.filter(memberships__school=school, memberships__role=Role.STUDENT,
                               memberships__status=Status.ACTIVE).distinct()


def outstanding_by_student(school, students=None):
    """{student_id: {currency: balance}} for many students at once (two queries)."""
    out = defaultdict(lambda: defaultdict(lambda: ZERO))
    ch = Charge.objects.filter(school=school, is_cancelled=False)
    pay = Payment.objects.filter(school=school, status=Payment.Status.CONFIRMED)
    if students is not None:
        ch, pay = ch.filter(student__in=students), pay.filter(student__in=students)
    for r in ch.values("student_id", "currency").annotate(t=Sum("amount")):
        out[r["student_id"]][r["currency"]] += r["t"]
    for r in pay.values("student_id", "currency").annotate(t=Sum("amount")):
        out[r["student_id"]][r["currency"]] -= r["t"]
    return out
