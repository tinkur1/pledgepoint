from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.models import User
from core.access import (can_manage_class, can_view_class, can_view_student, guardians_of, is_guardian_of, is_school_admin,
                         require, roles_in, student_classes, visible_classes)
from core.decorators import admin_required, school_required, search_required, staff_required

from . import forms, services
from .models import Enrollment, GradeBand, GuardianLink, Invite, Membership, Role, SchoolClass, Status, Term, Topic


def _class_or_404(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_view_class(request.user, klass))
    return klass


@school_required
def classes(request):
    qs = visible_classes(request.user, request.school).prefetch_related("teachers").annotate(
        n_students=Count("enrollments", filter=Q(enrollments__status=Status.ACTIVE), distinct=True))
    can_create = bool(request.roles & {"teacher", "admin"})
    return render(request, "schools/classes.html", {"classes": qs, "can_create": can_create})


@staff_required
def class_create(request):
    admin = "admin" in request.roles
    form = forms.SchoolClassForm(request.POST or None, school=request.school, can_pick_teachers=admin)
    if request.method == "POST" and form.is_valid():
        klass = form.save(commit=False)
        klass.school = request.school
        klass.save()
        form.save_m2m()
        if "teacher" in request.roles and not admin:
            klass.teachers.add(request.user)
        messages.success(request, f"{klass.name} created. Share the class code {klass.code} or invite students.")
        return redirect(klass)
    return render(request, "schools/class_form.html", {"form": form, "creating": True})


@staff_required
def class_edit(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    admin = is_school_admin(request.user, request.school)
    form = forms.SchoolClassForm(request.POST or None, instance=klass, school=request.school, can_pick_teachers=admin)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Class saved.")
        return redirect(klass)
    return render(request, "schools/class_form.html", {"form": form, "klass": klass})


@school_required
def class_detail(request, pk):
    klass = _class_or_404(request, pk)
    manage = can_manage_class(request.user, klass)
    from assessments.models import Exam
    from learning.models import Homework, LibraryItem
    homework = Homework.objects.filter(school_class=klass).order_by("-due_at")[:8]
    exams_qs = Exam.objects.filter(school_class=klass)
    if not manage:
        exams_qs = exams_qs.filter(is_published=True)
    ctx = {
        "klass": klass, "manage": manage,
        "homework": homework,
        "library": LibraryItem.objects.filter(school_class=klass)[:6],
        "exams": exams_qs[:8],
        "topics": klass.topics.all(),
        "n_students": klass.active_students().count(),
        "pending": klass.enrollments.filter(status=Status.PENDING).count() if manage else 0,
    }
    if "student" in request.roles:
        from learning.models import Submission
        ctx["my_submissions"] = {s.homework_id: s for s in Submission.objects.filter(
            student=request.user, homework__school_class=klass)}
    return render(request, "schools/class_detail.html", ctx)


@staff_required
def class_people(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    students = klass.active_students().order_by("first_name", "last_name")
    family = {s.pk: GuardianLink.objects.filter(student=s, school=request.school, status=Status.ACTIVE)
              .select_related("guardian") for s in students}
    rows = [{"student": s, "links": family[s.pk]} for s in students]
    invite_form = forms.InviteStudentsForm(request.POST if request.POST.get("action") == "invite" else None)
    if request.method == "POST" and request.POST.get("action") == "invite" and invite_form.is_valid():
        sent = 0
        for email in invite_form.cleaned_data["emails"]:
            inv = Invite.objects.create(school=request.school, email=email, role=Role.STUDENT, school_class=klass,
                                        invited_by=request.user)
            services.send_invite(inv)
            sent += 1
        messages.success(request, f"{sent} invitation(s) sent.")
        return redirect("schools:class_people", pk=klass.pk)
    open_invites = klass.invites.filter(accepted_at__isnull=True).order_by("-created_at")
    return render(request, "schools/class_people.html", {"klass": klass, "rows": rows, "invite_form": invite_form,
                                                         "open_invites": open_invites})


@staff_required
def invite_guardian(request, pk, student_pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    student = get_object_or_404(User, pk=student_pk, enrollments__school_class=klass, enrollments__status=Status.ACTIVE)
    form = forms.InviteGuardianForm(request.POST or None)
    login_form = forms.StudentLoginInviteForm(request.POST if request.POST.get("action") == "student_login" else None)
    if request.method == "POST" and request.POST.get("action") == "student_login" and not student.can_log_in:
        if login_form.is_valid():
            email = login_form.cleaned_data["email"].lower()
            if User.objects.filter(email__iexact=email).exclude(pk=student.pk).exists():
                login_form.add_error("email", "Another account already uses this email.")
            else:
                inv = Invite.objects.create(school=request.school, email=email, role=Role.STUDENT, school_class=klass,
                                            student=student, invited_by=request.user)
                services.send_invite(inv)
                messages.success(request, f"Login invitation sent to {email}.")
                return redirect("schools:class_people", pk=klass.pk)
    elif request.method == "POST" and form.is_valid():
        inv = Invite.objects.create(school=request.school, email=form.cleaned_data["email"], role=Role.GUARDIAN,
                                    student=student, relationship=form.cleaned_data["relationship"],
                                    invited_by=request.user)
        services.send_invite(inv)
        messages.success(request, f"Invitation sent. Once accepted, they'll follow {student.first_name}.")
        return redirect("schools:class_people", pk=klass.pk)
    return render(request, "schools/invite_guardian.html", {"klass": klass, "student": student, "form": form,
                                                            "login_form": login_form})


@staff_required
def class_topics(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    form = forms.TopicForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("delete"):
            Topic.objects.filter(pk=request.POST["delete"], school_class=klass).delete()
            return redirect("schools:class_topics", pk=klass.pk)
        if form.is_valid():
            name = form.cleaned_data["name"].strip()
            if klass.topics.filter(name__iexact=name).exists():
                form.add_error("name", "That topic is already on the list.")
            else:
                Topic.objects.create(school_class=klass, name=name, order=klass.topics.count())
                return redirect("schools:class_topics", pk=klass.pk)
    return render(request, "schools/class_topics.html", {"klass": klass, "form": form, "topics": klass.topics.all()})


@staff_required
def approvals(request):
    if request.method == "POST":
        kind, pk, decision = request.POST.get("kind"), request.POST.get("pk"), request.POST.get("decision")
        approve = decision == "approve"
        if kind == "enrollment":
            enr = get_object_or_404(Enrollment, pk=pk, school_class__school=request.school, status=Status.PENDING)
            require(services.can_decide_enrollment(request.user, enr))
            services.decide_enrollment(enr, request.user, approve)
            messages.success(request, f"{enr.student} {'approved' if approve else 'declined'}.")
        elif kind == "link":
            link = get_object_or_404(GuardianLink, pk=pk, school=request.school, status=Status.PENDING)
            require(services.can_decide_link(request.user, link))
            services.decide_link(link, request.user, approve)
            messages.success(request, f"{link.guardian} {'approved' if approve else 'declined'}.")
        return redirect("schools:approvals")
    enrollments, links = services.pending_for(request.user, request.school)
    return render(request, "schools/approvals.html", {"enrollments": enrollments, "links": links})


@school_required
def student_detail(request, pk):
    """A student's profile: classes, attendance, sport, clubs, leadership roles and awards, fees and reports.
    Seen by the student, their approved guardians, their teachers, school admins, and (fees only) the bursar."""
    from attendance.services import period_for, summary
    from core.access import can_see_fees, is_finance, is_staff_of_student
    from records.models import StudentActivity

    student = get_object_or_404(User, pk=pk)
    school = request.school
    is_self = student.pk == request.user.pk
    staff = is_staff_of_student(request.user, student, school)
    family = is_guardian_of(request.user, student, school)
    fees_ok = can_see_fees(request.user, student, school)
    require((is_self and "student" in request.roles) or staff or family or (fees_ok and is_finance(request.user, school)))
    full = is_self or staff or family
    ctx = {"student": student, "classes": student_classes(student, school), "staff": staff, "full": full,
           "fees_ok": fees_ok, "is_self": is_self}
    if full:
        start, end, term = period_for(school)
        ctx["attendance"] = summary(student, school, start, end)
        ctx["term"] = term
        acts = list(StudentActivity.objects.filter(school=school, student=student).select_related("term"))
        ctx["groups"] = [(label, [a for a in acts if a.kind == k]) for k, label in (
            ("leadership", "Leadership roles"), ("award", "Awards"), ("sport", "Sport"), ("club", "Clubs and societies"))]
        ctx["terms"] = school.terms.all()
    if staff:
        ctx["links"] = GuardianLink.objects.filter(student=student, school=school).exclude(
            status=Status.DECLINED).select_related("guardian")
    if fees_ok:
        from fees.services import balances
        ctx["balances"] = balances(student, school)
    return render(request, "schools/student_detail.html", ctx)


@search_required
def student_search(request):
    """Find a student. Admins and the bursar search the whole school (1,000+ students); teachers search the
    students in their own classes."""
    from django.core.paginator import Paginator
    from core.access import school_students

    school = request.school
    if request.roles & {"admin", "bursar"}:
        qs = school_students(school)
        class_choices = SchoolClass.objects.filter(school=school, is_archived=False)
    else:
        class_choices = SchoolClass.objects.filter(school=school, teachers=request.user, is_archived=False)
        qs = User.objects.filter(enrollments__school_class__in=class_choices,
                                 enrollments__status=Status.ACTIVE).distinct()
    q = request.GET.get("q", "").strip()[:80]
    for word in q.split():
        qs = qs.filter(Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(email__icontains=word))
    cls = request.GET.get("class", "")
    if cls.isdigit():
        qs = qs.filter(enrollments__school_class_id=int(cls), enrollments__school_class__in=class_choices,
                       enrollments__status=Status.ACTIVE)
    level = request.GET.get("level", "").strip()
    levels = sorted(set(class_choices.values_list("level", flat=True)))
    if level in levels:
        qs = qs.filter(enrollments__school_class__level=level, enrollments__school_class__school=school,
                       enrollments__status=Status.ACTIVE)
    qs = qs.distinct().order_by("first_name", "last_name")
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    rows = []
    for st in page:
        rows.append({"student": st, "classes": [c.name for c in student_classes(st, school)][:4]})
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "schools/student_search.html", {
        "page": page, "rows": rows, "q": q, "cls": cls, "level": level, "classes": class_choices,
        "levels": levels, "total": page.paginator.count, "qs": params.urlencode()})


@require_POST
@staff_required
def remove_link(request, pk):
    link = get_object_or_404(GuardianLink, pk=pk, school=request.school)
    require(services.can_decide_link(request.user, link))
    link.status = Status.REMOVED
    link.save(update_fields=["status"])
    from comms.models import Thread
    for t in Thread.objects.filter(school=request.school, student=link.student, participants=link.guardian):
        t.participants.remove(link.guardian)
    messages.success(request, f"{link.guardian} no longer follows {link.student}.")
    return redirect("schools:student_detail", pk=link.student_id)


@require_POST
@staff_required
def remove_student(request, pk, student_pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    Enrollment.objects.filter(school_class=klass, student_id=student_pk).update(status=Status.REMOVED)
    messages.success(request, "Student removed from the class.")
    return redirect("schools:class_people", pk=klass.pk)


# ---------------------------------------------------------------- school administration
@admin_required
def people(request):
    form = forms.InviteStaffForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        inv = Invite.objects.create(school=request.school, email=form.cleaned_data["email"],
                                    role=form.cleaned_data["role"], invited_by=request.user)
        services.send_invite(inv)
        messages.success(request, f"Invitation sent to {inv.email}.")
        return redirect("schools:people")
    staff = Membership.objects.filter(school=request.school, role__in=[Role.ADMIN, Role.TEACHER, Role.BURSAR],
                                      status=Status.ACTIVE).select_related("user").order_by("user__first_name")
    counts = {r: Membership.objects.filter(school=request.school, role=r, status=Status.ACTIVE).count()
              for r in (Role.STUDENT, Role.GUARDIAN, Role.TEACHER)}
    open_invites = Invite.objects.filter(school=request.school, accepted_at__isnull=True,
                                         role__in=[Role.ADMIN, Role.TEACHER, Role.BURSAR]).order_by("-created_at")
    return render(request, "schools/people.html", {"form": form, "staff": staff, "counts": counts,
                                                   "open_invites": open_invites})


@admin_required
def school_settings(request):
    school = request.school
    form = forms.SchoolSettingsForm(request.POST if request.POST.get("action") == "settings" else None, instance=school)
    band_form = forms.GradeBandForm(request.POST if request.POST.get("action") == "band" else None)
    term_form = forms.TermForm(request.POST if request.POST.get("action") == "term" else None)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "settings" and form.is_valid():
            form.save()
            messages.success(request, "School settings saved.")
            return redirect("schools:settings")
        if action == "band" and band_form.is_valid():
            b = band_form.save(commit=False)
            b.school = school
            b.save()
            return redirect("schools:settings")
        if action == "term" and term_form.is_valid():
            t = term_form.save(commit=False)
            t.school = school
            t.save()
            return redirect("schools:settings")
        if action == "delete_band":
            GradeBand.objects.filter(pk=request.POST.get("pk"), school=school).delete()
            return redirect("schools:settings")
        if action == "delete_term":
            Term.objects.filter(pk=request.POST.get("pk"), school=school).delete()
            return redirect("schools:settings")
    return render(request, "schools/settings.html", {"form": form, "band_form": band_form, "term_form": term_form,
                                                     "bands": school.grade_bands.all(), "terms": school.terms.all()})


@require_POST
@school_required
def cancel_invite(request, pk):
    inv = get_object_or_404(Invite, pk=pk, school=request.school, accepted_at__isnull=True)
    allowed = is_school_admin(request.user, request.school) or (
        inv.school_class and can_manage_class(request.user, inv.school_class)) or inv.invited_by_id == request.user.pk
    require(allowed)
    inv.delete()
    messages.success(request, "Invitation cancelled.")
    back = request.POST.get("back", "")
    if back and url_has_allowed_host_and_scheme(back, {request.get_host()}):
        return redirect(back)
    return redirect("core:today")
