from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from comms.services import notify
from core import csvsafe
from core.access import (can_see_fees, children_of, is_finance, is_guardian_of, require, school_students,
                         student_classes)
from core.decorators import finance_required, school_required
from schools.models import SchoolClass, Status

from . import forms, services
from .models import Charge, Payment


def _student(request, pk):
    student = get_object_or_404(User, pk=pk)
    require(can_see_fees(request.user, student, request.school))
    return student


def _save_proof(payment):
    if payment.proof and hasattr(payment.proof, "size"):
        payment.proof_size = payment.proof.size or 0


@school_required
def home(request):
    school = request.school
    if is_finance(request.user, school):
        totals = []
        for cur in school.currency_list():
            billed = Charge.objects.filter(school=school, currency=cur, is_cancelled=False).aggregate(t=Sum("amount"))["t"] or 0
            paid = Payment.objects.filter(school=school, currency=cur, status=Payment.Status.CONFIRMED) \
                .aggregate(t=Sum("amount"))["t"] or 0
            month = Payment.objects.filter(school=school, currency=cur, status=Payment.Status.CONFIRMED,
                                           paid_on__gte=timezone.localdate().replace(day=1)).aggregate(t=Sum("amount"))["t"] or 0
            totals.append({"currency": cur, "billed": billed, "paid": paid, "outstanding": billed - paid, "month": month})
        pending = Payment.objects.filter(school=school, status=Payment.Status.PENDING).select_related("student")
        recent = Payment.objects.filter(school=school, status=Payment.Status.CONFIRMED).select_related("student")[:8]
        return render(request, "fees/home_finance.html", {"totals": totals, "pending": pending[:8],
                                                          "pending_count": pending.count(), "recent": recent})
    kids = list(children_of(request.user, school))
    people = kids if kids else ([request.user] if "student" in request.roles and school.students_see_fees else [])
    cards = [{"student": s, "balances": services.balances(s, school), "due": services.next_due(s, school)} for s in people]
    return render(request, "fees/home_family.html", {"cards": cards})


@school_required
def statement(request, pk):
    school = request.school
    student = _student(request, pk)
    charges = Charge.objects.filter(school=school, student=student).select_related("term")
    payments = Payment.objects.filter(school=school, student=student).select_related("for_charge")
    return render(request, "fees/statement.html", {
        "student": student, "charges": charges, "payments": payments, "balances": services.balances(student, school),
        "due": services.next_due(student, school, limit=10), "finance": is_finance(request.user, school),
        "can_report": is_guardian_of(request.user, student, school), "classes": student_classes(student, school)})


@school_required
def pay(request, pk):
    """How to pay (EcoCash, bank, cash, online) and 'I've paid'. The school confirms before it counts."""
    school = request.school
    student = get_object_or_404(User, pk=pk)
    require(is_guardian_of(request.user, student, school))
    form = forms.PaymentForm(request.POST or None, request.FILES or None, school=school, student=student,
                             initial={"for_charge": request.GET.get("charge")})
    if request.method == "POST" and form.is_valid():
        p = form.save(commit=False)
        p.school, p.student, p.submitted_by, p.status = school, student, request.user, Payment.Status.PENDING
        _save_proof(p)
        p.save()
        notify(services.finance_staff(school), school, "payment_reported",
               f"{request.user} reported a payment for {student}: {p.currency} {p.amount:,.2f} by {p.get_method_display()}",
               "/fees/payments/pending/", email=False)
        messages.success(request, "Thank you. The school will check the payment and confirm it. You'll get a notification.")
        return redirect("fees:statement", pk=student.pk)
    return render(request, "fees/pay.html", {"student": student, "form": form,
                                             "due": services.next_due(student, school, limit=10)})


@finance_required
def record(request, pk):
    school = request.school
    student = _student(request, pk)
    form = forms.PaymentForm(request.POST or None, request.FILES or None, school=school, student=student, finance=True)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            p = form.save(commit=False)
            p.school, p.student, p.submitted_by = school, student, request.user
            _save_proof(p)
            p.save()
            services.confirm_payment(p, request.user)
        messages.success(request, f"Payment recorded. Receipt {p.receipt_label}.")
        return redirect(p)
    return render(request, "fees/record.html", {"student": student, "form": form})


@finance_required
def pending(request):
    school = request.school
    if request.method == "POST":
        pk = request.POST.get("pk", "")
        if not pk.isdigit():
            raise Http404
        p = get_object_or_404(Payment, pk=pk, school=school)
        if p.status != Payment.Status.PENDING:
            messages.info(request, f"That payment was already {p.get_status_display().lower()} by someone else.")
            return redirect("fees:pending")
        if request.POST.get("decision") == "confirm":
            if services.confirm_payment(p, request.user):
                messages.success(request, f"Confirmed. Receipt {p.receipt_label}. The family has been told.")
            else:
                messages.info(request, f"Already confirmed, receipt {p.receipt_label}.")
        else:
            reason = request.POST.get("reason", "").strip()
            if not reason:
                messages.error(request, "Say why the payment can't be confirmed, so the family knows what to do.")
                return redirect("fees:pending")
            if services.reject_payment(p, request.user, reason):
                messages.success(request, "Marked as not confirmed. The family has been told why.")
            else:
                messages.info(request, "Someone else dealt with that payment first. Nothing was changed.")
        return redirect("fees:pending")
    items = Payment.objects.filter(school=school, status=Payment.Status.PENDING).select_related(
        "student", "submitted_by", "for_charge").order_by("created_at")
    return render(request, "fees/pending.html", {"items": items})


@school_required
def payment_detail(request, pk):
    p = get_object_or_404(Payment.objects.select_related("student", "for_charge", "confirmed_by"), pk=pk,
                          school=request.school)
    require(can_see_fees(request.user, p.student, request.school))
    return render(request, "fees/payment_detail.html", {"p": p, "finance": is_finance(request.user, request.school)})


@finance_required
def charge_new(request):
    school = request.school
    form = forms.ChargeForm(request.POST or None, school=school, initial={
        "currency": school.currency_list()[0], "who": "student" if request.GET.get("student") else "class",
        "student": request.GET.get("student")})
    picked = None
    sid = (request.POST.get("student") if request.method == "POST" else request.GET.get("student")) or ""
    if sid.isdigit():
        picked = school_students(school).filter(pk=int(sid)).first()
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        who = d["who"]
        if who == "student":
            students = [picked] if picked else []
        elif who == "class":
            students = list(d["school_class"].active_students())
        elif who == "level":
            students = list(User.objects.filter(enrollments__school_class__school=school,
                                                enrollments__school_class__level=d["level"],
                                                enrollments__status=Status.ACTIVE).distinct())
        else:
            students = list(school_students(school))
        if not students:
            form.add_error(None, "Nobody matches that choice yet.")
        else:
            n = services.bill_students(students, school, request.user, title=d["title"], category=d["category"],
                                       amount=d["amount"], currency=d["currency"], due_date=d["due_date"],
                                       term=d["term"], notes=d["notes"])
            messages.success(request, f"Added to {n} student statement(s). Families have been notified.")
            return redirect("fees:home")
    return render(request, "fees/charge_form.html", {"form": form, "picked": picked})


@require_POST
@finance_required
def charge_cancel(request, pk):
    c = get_object_or_404(Charge, pk=pk, school=request.school)
    c.is_cancelled = True
    c.save(update_fields=["is_cancelled"])
    messages.success(request, f"Cancelled: {c.title}.")
    return redirect("fees:statement", pk=c.student_id)


@finance_required
def balances_list(request):
    """Who owes what. Searchable, filterable, and downloadable for the bursar's own records."""
    school = request.school
    qs = school_students(school)
    q = request.GET.get("q", "").strip()[:80]
    for word in q.split():
        qs = qs.filter(Q(first_name__icontains=word) | Q(last_name__icontains=word))
    cls = request.GET.get("class", "")
    if cls.isdigit():
        qs = qs.filter(enrollments__school_class_id=int(cls), enrollments__school_class__school=school,
                       enrollments__status=Status.ACTIVE)
    qs = qs.distinct().order_by("last_name", "first_name")
    owing = request.GET.get("owing") == "1"
    currencies = school.currency_list()
    if request.GET.get("format") == "csv":
        bal = services.outstanding_by_student(school, qs)
        resp = HttpResponse(content_type="text/csv")
        resp["Content-Disposition"] = f'attachment; filename="balances-{timezone.localdate():%Y-%m-%d}.csv"'
        w = csvsafe.writer(resp)
        w.writerow(["Student", "Classes"] + [f"Balance {c}" for c in currencies])
        for st in qs:
            row = bal.get(st.pk, {})
            if owing and not any(row.get(c, 0) > 0 for c in currencies):
                continue
            w.writerow([str(st), "; ".join(c.name for c in student_classes(st, school))] +
                       [f"{row.get(c, Decimal('0')):.2f}" for c in currencies])
        return resp
    if owing:
        bal_all = services.outstanding_by_student(school, qs)
        ids = [sid for sid, row in bal_all.items() if any(v > 0 for v in row.values())]
        qs = qs.filter(pk__in=ids)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    bal = services.outstanding_by_student(school, list(page.object_list))
    rows = [{"student": st, "bal": [(c, bal.get(st.pk, {}).get(c, Decimal("0"))) for c in currencies]} for st in page]
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "fees/balances.html", {
        "page": page, "rows": rows, "q": q, "cls": cls, "owing": owing, "currencies": currencies,
        "classes": SchoolClass.objects.filter(school=school, is_archived=False), "qs": params.urlencode()})


@finance_required
def payment_settings(request):
    form = forms.PaymentSettingsForm(request.POST or None, instance=request.school)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Payment details saved. Families see them on the Pay page.")
        return redirect("fees:home")
    return render(request, "fees/settings.html", {"form": form})


@school_required
def statement_pdf(request, pk):
    from core.pdf import fee_statement
    student = _student(request, pk)
    return fee_statement(student, request.school)


@school_required
def receipt_pdf(request, pk):
    from core.pdf import receipt
    p = get_object_or_404(Payment, pk=pk, school=request.school, status=Payment.Status.CONFIRMED)
    require(can_see_fees(request.user, p.student, request.school))
    return receipt(p)
