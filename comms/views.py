from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from core.access import (can_manage_class, can_use_thread, can_view_student, children_of, guardians_of, is_guardian_of,
                         is_school_admin, require, student_classes, teaches_student, visible_classes)
from core.decorators import school_required, staff_required
from schools.models import GuardianLink, Role, Status

from .models import Announcement, AnnouncementReceipt, Message, MessageSeen, Thread
from .services import notify


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["school_class", "audience", "title", "body", "requires_ack"]
        widgets = {"body": forms.Textarea(attrs={"rows": 6})}
        labels = {"school_class": "Send to", "audience": "Who"}
        help_texts = {"requires_ack": "For permission slips, meetings and anything you need confirmed. "
                                      "You'll see who has acknowledged."}

    def __init__(self, *args, user=None, school=None, **kwargs):
        super().__init__(*args, **kwargs)
        admin = is_school_admin(user, school)
        classes = visible_classes(user, school)
        self.fields["school_class"].queryset = classes if admin else classes.filter(teachers=user)
        self.fields["school_class"].required = not admin
        self.fields["school_class"].empty_label = "The whole school" if admin else None


def recipients_for(announcement):
    school = announcement.school
    if announcement.school_class_id:
        students = announcement.school_class.active_students()
    else:
        students = User.objects.filter(memberships__school=school, memberships__role=Role.STUDENT,
                                       memberships__status=Status.ACTIVE).distinct()
    people = set()
    if announcement.audience in (Announcement.Audience.STUDENTS, Announcement.Audience.EVERYONE):
        people |= set(students)
    if announcement.audience in (Announcement.Audience.GUARDIANS, Announcement.Audience.EVERYONE):
        people |= set(User.objects.filter(children_links__student__in=students, children_links__school=school,
                                          children_links__status=Status.ACTIVE).distinct())
    return people


@school_required
def announcements(request):
    mine = Announcement.objects.filter(school=request.school, receipts__user=request.user).annotate(
        seen=Exists(AnnouncementReceipt.objects.filter(announcement=OuterRef("pk"), user=request.user,
                                                       seen_at__isnull=False)),
        acked=Exists(AnnouncementReceipt.objects.filter(announcement=OuterRef("pk"), user=request.user,
                                                        acknowledged_at__isnull=False)))
    sent = None
    if request.roles & {"teacher", "admin"}:
        sent = Announcement.objects.filter(school=request.school, author=request.user).annotate(
            n=Count("receipts"), n_seen=Count("receipts", filter=Q(receipts__seen_at__isnull=False)),
            n_ack=Count("receipts", filter=Q(receipts__acknowledged_at__isnull=False)))
    return render(request, "comms/announcements.html", {"mine": mine, "sent": sent})


@staff_required
def announcement_create(request):
    form = AnnouncementForm(request.POST or None, user=request.user, school=request.school,
                            initial={"school_class": request.GET.get("class")})
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        if a.school_class:
            require(can_manage_class(request.user, a.school_class))
        else:
            require(is_school_admin(request.user, request.school))
        a.school, a.author = request.school, request.user
        with transaction.atomic():
            a.save()
            people = recipients_for(a)
            AnnouncementReceipt.objects.bulk_create([AnnouncementReceipt(announcement=a, user=p) for p in people])
        prefix = "Please acknowledge: " if a.requires_ack else ""
        notify(people, request.school, "announcement", f"{prefix}{a.title}", a.get_absolute_url(),
               email_subject=f"{request.school}: {a.title}")
        messages.success(request, f"Sent to {len(people)} {'person' if len(people) == 1 else 'people'}. "
                                  "You'll see who has read it.")
        return redirect(a)
    return render(request, "comms/announcement_form.html", {"form": form})


@school_required
def announcement_detail(request, pk):
    a = get_object_or_404(Announcement.objects.select_related("school_class", "author"), pk=pk, school=request.school)
    receipt = AnnouncementReceipt.objects.filter(announcement=a, user=request.user).first()
    is_author_side = a.author_id == request.user.pk or is_school_admin(request.user, request.school) or (
        a.school_class and can_manage_class(request.user, a.school_class))
    require(receipt is not None or is_author_side)
    if receipt and request.method == "POST" and request.POST.get("ack") and a.requires_ack:
        receipt.acknowledged_at = receipt.acknowledged_at or timezone.now()
        receipt.seen_at = receipt.seen_at or timezone.now()
        receipt.save()
        messages.success(request, "Acknowledged. The school can see you've confirmed.")
        return redirect(a)
    if receipt and not receipt.seen_at:
        receipt.seen_at = timezone.now()
        receipt.save(update_fields=["seen_at"])
    ctx = {"a": a, "receipt": receipt, "author_side": is_author_side}
    if is_author_side:
        receipts = list(a.receipts.select_related("user").order_by("seen_at", "user__first_name"))
        kids_of = {}
        for lk in GuardianLink.objects.filter(
                school=request.school, status=Status.ACTIVE, guardian__in=[r.user for r in receipts]).select_related("student"):
            kids_of.setdefault(lk.guardian_id, []).append(lk.student.first_name)
        for r in receipts:
            r.kids = kids_of.get(r.user_id, [])
        ctx.update({"receipts": receipts, "n_seen": sum(1 for r in receipts if r.seen_at),
                    "n_ack": sum(1 for r in receipts if r.acknowledged_at)})
    return render(request, "comms/announcement_detail.html", ctx)


# ---------------------------------------------------------------- private conversations
@school_required
def threads(request):
    qs = Thread.objects.filter(school=request.school, participants=request.user).select_related("student", "school").annotate(
        unread=Count("messages", filter=~Q(messages__author=request.user) & ~Q(messages__seen_by__user=request.user),
                     distinct=True))
    return render(request, "comms/threads.html", {"threads": [t for t in qs if can_use_thread(request.user, t)]})


class ThreadForm(forms.Form):
    subject = forms.CharField(max_length=160)
    body = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}), label="Message")


@school_required
def thread_create(request):
    sid = request.GET.get("student") or request.POST.get("student")
    student = get_object_or_404(User, pk=sid) if sid else None
    staff = bool(request.roles & {"teacher", "admin"})
    if student is None:
        kids = list(children_of(request.user, request.school))
        if len(kids) == 1:
            return redirect(f"{request.path}?student={kids[0].pk}")
        return render(request, "comms/thread_pick.html", {"kids": kids})
    require(can_view_student(request.user, student, request.school))
    form = ThreadForm(request.POST or None)
    guardian_side = is_guardian_of(request.user, student, request.school)
    teacher_choices = []
    if guardian_side:
        teacher_choices = list(User.objects.filter(teaching_classes__in=student_classes(student, request.school))
                               .distinct().order_by("first_name"))
    elif not (staff and (teaches_student(request.user, student, request.school) or is_school_admin(request.user, request.school))):
        require(False)
    family = list(guardians_of(student, request.school))
    if request.method == "POST" and form.is_valid():
        if guardian_side:
            teacher = next((t for t in teacher_choices if str(t.pk) == request.POST.get("teacher")), None)
            if teacher is None:
                form.add_error(None, "Choose which teacher to message.")
        if not form.errors:
            with transaction.atomic():
                t = Thread.objects.create(school=request.school, student=student, subject=form.cleaned_data["subject"],
                                          created_by=request.user)
                people = {request.user}
                if guardian_side:
                    people.add(teacher)
                else:
                    people |= set(family)
                    if request.POST.get("include_student") and student.can_log_in:
                        people.add(student)
                t.participants.set(people)
                Message.objects.create(thread=t, author=request.user, body=form.cleaned_data["body"])
            notify(people - {request.user}, request.school, "message", f"Message from {request.user}: {t.subject}",
                   t.get_absolute_url(), about_student=student)
            return redirect(t)
    return render(request, "comms/thread_form.html", {"form": form, "student": student, "family": family,
                                                      "guardian_side": guardian_side, "teachers": teacher_choices})


@school_required
def thread_detail(request, pk):
    t = get_object_or_404(Thread.objects.select_related("student"), pk=pk, school=request.school)
    require(can_use_thread(request.user, t))
    if request.method == "POST":
        body = request.POST.get("body", "").strip()
        if body:
            Message.objects.create(thread=t, author=request.user, body=body[:5000])
            t.updated_at = timezone.now()
            t.save(update_fields=["updated_at"])
            notify([p for p in t.participants.exclude(pk=request.user.pk) if can_use_thread(p, t)], request.school, "message",
                   f"{request.user} replied: {t.subject}", t.get_absolute_url(), about_student=t.student)
        return redirect(t)
    msgs = list(t.messages.select_related("author").prefetch_related("seen_by__user"))
    MessageSeen.objects.bulk_create([MessageSeen(message=m, user=request.user) for m in msgs
                                     if m.author_id != request.user.pk], ignore_conflicts=True)
    participants = list(t.participants.all())
    for m in msgs:
        m.seen_names = [s.user.first_name for s in m.seen_by.all() if s.user_id != m.author_id]
    return render(request, "comms/thread_detail.html", {"t": t, "msgs": msgs, "participants": participants})
