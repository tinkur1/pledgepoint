import hashlib
import mimetypes
from pathlib import Path
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.utils import timezone
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from accounts.forms import ProfileForm
from assessments.models import Attempt, Exam, ExamResult
from comms.models import AnnouncementReceipt, Notification, Thread
from learning.models import Homework, HomeworkAttachment, LibraryItem, Submission, SubmissionFile
from schools.models import Enrollment, GuardianLink, Membership, SchoolClass, Status
from schools.services import pending_for

from .access import (can_manage_class, can_use_thread, can_view_class, children_of, can_see_fees, is_finance, is_guardian_of, require,
                     student_classes)


def _student_today(student, school, now):
    classes = list(student_classes(student, school))
    subs = {s.homework_id: s for s in Submission.objects.filter(student=student, homework__school_class__in=classes)}
    hw = Homework.objects.filter(school_class__in=classes, due_at__gte=now - timedelta(days=14)).select_related(
        "school_class").order_by("due_at")
    due = [h for h in hw if h.pk not in subs and h.due_at >= now]
    missing = [h for h in hw if h.pk not in subs and h.due_at < now]
    returned = [s for s in Submission.objects.filter(student=student, state=Submission.State.RETURNED,
                                                     homework__school_class__school=school,
                                                     marked_at__gte=now - timedelta(days=14))
                .select_related("homework__school_class").order_by("-marked_at")[:5]]
    attempted = set(Attempt.objects.filter(student=student).values_list("exam_id", flat=True))
    papers = [e for e in Exam.objects.filter(school_class__in=classes, is_published=True, kind=Exam.Kind.CLASS_MOCK)
              .select_related("school_class") if e.is_open(now) and e.pk not in attempted]
    results = list(ExamResult.objects.filter(student=student, exam__results_released=True,
                                             exam__school_class__school=school,
                                             exam__released_at__gte=now - timedelta(days=21))
                   .select_related("exam__school_class").order_by("-exam__released_at")[:5])
    from attendance.views import todays_lessons
    out = {"due": due, "missing": missing, "returned": returned, "papers": papers, "results": results,
           "classes": classes, "lessons": todays_lessons(classes)}
    return out


def _fees_card(viewer, student, school):
    from core.access import can_see_fees
    from fees.services import balances, next_due
    if not can_see_fees(viewer, student, school):
        return None
    bal = [b for b in balances(student, school) if b["balance"] or b["pending"]]
    return {"balances": bal, "due": next_due(student, school, limit=2)}


@login_required
def today(request):
    now = timezone.now()
    school = request.school
    ctx = {"now": now}
    pending = {
        "enrollments": Enrollment.objects.filter(Q(student=request.user) | Q(requested_by=request.user),
                                                 status=Status.PENDING).select_related("school_class__school", "student"),
        "links": GuardianLink.objects.filter(guardian=request.user, status=Status.PENDING).select_related("student", "school"),
    }
    ctx["pending"] = pending
    if school is None:
        return render(request, "core/today_empty.html", ctx)

    notices = AnnouncementReceipt.objects.filter(user=request.user, announcement__school=school).filter(
        Q(seen_at__isnull=True) | Q(announcement__requires_ack=True, acknowledged_at__isnull=True)).select_related(
        "announcement")[:5]
    ctx["notices"] = notices
    ctx["unread_threads"] = [t for t in Thread.objects.filter(school=school, participants=request.user).filter(
        messages__isnull=False).exclude(messages__author=request.user).exclude(
        messages__seen_by__user=request.user).select_related("student", "school").distinct()[:5]
        if can_use_thread(request.user, t)]

    mine = SchoolClass.objects.filter(school=school, teachers=request.user, is_archived=False)
    if "teacher" in request.roles and mine.exists():
        from attendance.models import Register
        from attendance.views import todays_lessons
        today_d = timezone.localdate()
        taken = set(Register.objects.filter(school_class__in=mine, date=today_d).values_list("school_class_id", flat=True))
        to_mark = Submission.objects.filter(homework__school_class__in=mine, state=Submission.State.SUBMITTED)
        ctx["teacher"] = {
            "to_mark": to_mark.select_related("student", "homework__school_class").order_by("submitted_at")[:6],
            "to_mark_count": to_mark.count(),
            "written_count": Attempt.objects.filter(exam__school_class__in=mine, needs_marking=True,
                                                    submitted_at__isnull=False).count(),
            "approvals": sum(x.count() for x in pending_for(request.user, school)),
            "upcoming": Homework.objects.filter(school_class__in=mine, due_at__gte=now - timedelta(days=2),
                                                due_at__lte=now + timedelta(days=10)).select_related("school_class")
            .annotate(n_in=Count("submissions")).order_by("due_at")[:6],
            "to_release": [e for e in Exam.objects.filter(school_class__in=mine, results_released=False).exclude(
                kind=Exam.Kind.PRACTICE).select_related("school_class") if e.kind == Exam.Kind.TERM or
                (e.closes_at and e.closes_at < now)][:5],
            "classes": [{"klass": c, "register_taken": c.pk in taken} for c in mine],
            "lessons": todays_lessons(mine),
        }
    if request.roles & {"admin", "bursar"}:
        from attendance.models import Mark, Register
        from fees.models import Payment
        today_d = timezone.localdate()
        all_classes = SchoolClass.objects.filter(school=school, is_archived=False)
        ctx["admin"] = {r: Membership.objects.filter(school=school, role=r, status=Status.ACTIVE).count()
                        for r in ("student", "guardian", "teacher")}
        ctx["admin"].update({
            "is_admin": "admin" in request.roles,
            "classes": all_classes.count(),
            "approvals": sum(x.count() for x in pending_for(request.user, school)) if "admin" in request.roles else 0,
            "registers": Register.objects.filter(school_class__in=all_classes, date=today_d).count(),
            "away": Mark.objects.filter(register__school_class__school=school, register__date=today_d,
                                        status__in=[Mark.Status.ABSENT, Mark.Status.LATE]).count(),
            "payments_waiting": Payment.objects.filter(school=school, status=Payment.Status.PENDING).count(),
            "class_list": all_classes.prefetch_related("teachers")[:8],
            "pending_list": Payment.objects.filter(school=school, status=Payment.Status.PENDING)
            .select_related("student").order_by("created_at")[:5],
            "recent_list": Payment.objects.filter(school=school, status=Payment.Status.CONFIRMED)
            .select_related("student").order_by("-confirmed_at")[:5],
        })
    if "student" in request.roles:
        ctx["student"] = _student_today(request.user, school, now)
        ctx["student_fees"] = _fees_card(request.user, request.user, school)
    kids = list(children_of(request.user, school))
    if kids:
        sel = request.GET.get("child")
        child = next((k for k in kids if str(k.pk) == sel), kids[0])
        ctx["kids"], ctx["child"] = kids, child
        ctx["child_today"] = _student_today(child, school, now)
        ctx["child_fees"] = _fees_card(request.user, child, school)
    return render(request, "core/today.html", ctx)


@login_required
def notifications(request):
    qs = Notification.objects.filter(user=request.user).select_related("school")[:100]
    if request.method == "POST":
        Notification.objects.filter(user=request.user, read_at__isnull=True).update(read_at=timezone.now())
        return redirect("core:notifications")
    return render(request, "core/notifications.html", {"items": qs})


@login_required
def notification_open(request, pk):
    n = get_object_or_404(Notification, pk=pk, user=request.user)
    if not n.read_at:
        n.read_at = timezone.now()
        n.save(update_fields=["read_at"])
    if n.school_id and n.school_id != request.session.get("school_id"):
        if Membership.objects.filter(user=request.user, school_id=n.school_id, status=Status.ACTIVE).exists():
            request.session["school_id"] = n.school_id
    url = n.url if n.url.startswith("/") and not n.url.startswith("//") else "/"
    return redirect(url)


@require_POST
@login_required
def switch_school(request):
    sid = request.POST.get("school", "")
    if sid.isdigit() and Membership.objects.filter(user=request.user, school_id=int(sid), status=Status.ACTIVE).exists():
        request.session["school_id"] = int(sid)
    return redirect("core:today")


@login_required
def me(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Saved.")
        return redirect("core:me")
    memberships = Membership.objects.filter(user=request.user).select_related("school").order_by("school__name")
    kids = GuardianLink.objects.filter(guardian=request.user).exclude(status=Status.REMOVED).select_related("student", "school")
    return render(request, "core/me.html", {"form": form, "memberships": memberships, "kids": kids,
                                            "is_student": request.user.memberships.filter(role="student").exists()})


# ---------------------------------------------------------------- private files
@login_required
def protected_file(request, kind, pk):
    """Every uploaded file is checked against the same rules as the page it belongs to."""
    if kind == "submission":
        obj = get_object_or_404(SubmissionFile.objects.select_related("submission__homework__school_class__school",
                                                                       "submission__student"), pk=pk)
        sub = obj.submission
        klass = sub.homework.school_class
        # The student, their approved guardians, or staff who manage THIS class (not any teacher of the child).
        require(request.user.pk == sub.student_id or can_manage_class(request.user, klass) or
                is_guardian_of(request.user, sub.student, klass.school))
    elif kind == "homework":
        obj = get_object_or_404(HomeworkAttachment.objects.select_related("homework__school_class__school"), pk=pk)
        require(can_view_class(request.user, obj.homework.school_class))
    elif kind == "library":
        obj = get_object_or_404(LibraryItem.objects.select_related("school_class__school"), pk=pk)
        require(can_view_class(request.user, obj.school_class) and bool(obj.file))
    elif kind == "proof":
        from fees.models import Payment
        if request.school is None:
            raise Http404
        pay = get_object_or_404(Payment, pk=pk, school=request.school)
        # Same rule as the payment page itself.
        require(bool(pay.proof) and can_see_fees(request.user, pay.student, request.school))

        class _Proof:  # same shape as the other file records
            file = pay.proof
            original_name = f"payment-proof-{pay.pk}{Path(pay.proof.name).suffix}"
        obj = _Proof
    else:
        raise Http404
    try:
        fh = obj.file.open("rb")
    except FileNotFoundError:
        raise Http404
    ctype = mimetypes.guess_type(obj.file.name)[0] or "application/octet-stream"
    inline = ctype.startswith(("image/", "audio/", "video/")) or ctype == "application/pdf"
    resp = FileResponse(fh, content_type=ctype, as_attachment=not inline,
                        filename=obj.original_name or obj.file.name.rsplit("/", 1)[-1])
    resp["Cache-Control"] = "private, max-age=3600"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# ---------------------------------------------------------------- installable app
def manifest(request):
    data = {
        "name": "PledgePoint Edu",
        "short_name": "PledgePoint",
        "description": "Homework, results, mock exams and school messages for students, families and teachers.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#FAF8F5",
        "theme_color": "#CC2230",
        "icons": [
            {"src": static("img/android-chrome-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("img/android-chrome-512.png"), "sizes": "512x512", "type": "image/png"},
            {"src": static("img/android-chrome-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    resp = JsonResponse(data)
    resp["Content-Type"] = "application/manifest+json"
    return resp


@cache_control(no_cache=True)
def service_worker(request):
    assets = [static("css/app.css"), static("js/app.js"), static("js/theme.js"),
              static("fonts/lexend-latin-400-normal.woff2"), static("fonts/lexend-latin-500-normal.woff2"),
              static("img/pledgepoint-edu-logo.svg"), static("img/pledgepoint-tick-red.svg")]
    version = hashlib.sha256("|".join(assets).encode()).hexdigest()[:12]
    js = render(request, "core/sw.js", {"assets": assets, "version": version},
                content_type="application/javascript").content
    resp = HttpResponse(js, content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    return resp


def offline(request):
    return render(request, "core/offline.html")


def health(request):
    return HttpResponse("ok", content_type="text/plain")
