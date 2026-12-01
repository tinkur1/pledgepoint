from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from comms.services import notify, notify_student_and_family
from core.access import (can_manage_class, can_view_class, children_of, is_guardian_of, is_student_in, require)
from core.decorators import school_required, staff_required
from schools.models import SchoolClass, Status

from . import forms
from .models import Homework, HomeworkAttachment, LibraryItem, Submission, SubmissionFile


def _stored(model_cls, owner_field, owner, upload):
    obj = model_cls(**{owner_field: owner, "file": upload, "original_name": upload.name[:255]})
    obj.capture_file_meta()
    obj.save()
    return obj


@staff_required
def homework_create(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    form = forms.HomeworkForm(request.POST or None, request.FILES or None, school_class=klass)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            hw = form.save(commit=False)
            hw.school_class, hw.created_by = klass, request.user
            hw.save()
            form.save_m2m()
            for f in form.cleaned_data["attachments"]:
                _stored(HomeworkAttachment, "homework", hw, f)
        for student in klass.active_students():
            notify_student_and_family(student, request.school, "homework_set",
                                      f"New homework in {klass.subject}: {hw.title}", hw.get_absolute_url())
        messages.success(request, "Homework set. Students and their families have been notified.")
        return redirect(hw)
    return render(request, "learning/homework_form.html", {"form": form, "klass": klass})


@school_required
def homework_detail(request, pk):
    hw = get_object_or_404(Homework.objects.select_related("school_class"), pk=pk, school_class__school=request.school)
    klass = hw.school_class
    require(can_view_class(request.user, klass))
    ctx = {"hw": hw, "klass": klass, "manage": can_manage_class(request.user, klass)}
    if ctx["manage"]:
        students = list(klass.active_students())
        subs = {s.student_id: s for s in hw.submissions.select_related("student").prefetch_related("files")}
        ctx["rows"] = [{"student": st, "sub": subs.get(st.pk)} for st in students]
        ctx["n_in"] = sum(1 for r in ctx["rows"] if r["sub"])
        ctx["n_marked"] = sum(1 for r in ctx["rows"] if r["sub"] and r["sub"].state == Submission.State.RETURNED)
    if is_student_in(request.user, klass):
        sub = Submission.objects.filter(homework=hw, student=request.user).prefetch_related("files").first()
        ctx["sub"] = sub
        ctx["just_submitted"] = request.GET.get("handed") == "1"
        if not sub or sub.state == Submission.State.SUBMITTED:
            form = forms.SubmissionForm(request.POST or None, request.FILES or None)
            if request.method == "POST" and form.is_valid():
                with transaction.atomic():
                    sub, created = Submission.objects.get_or_create(homework=hw, student=request.user)
                    sub.text = form.cleaned_data["text"]
                    sub.submitted_at = timezone.now()
                    sub.state = Submission.State.SUBMITTED
                    sub.save()
                    for f in form.cleaned_data["files"]:
                        _stored(SubmissionFile, "submission", sub, f)
                notify(klass.teachers.all(), request.school, "homework_submitted",
                       f"{request.user} handed in {hw.title}", f"/submissions/{sub.pk}/", email=False)
                return redirect(f"{hw.get_absolute_url()}?handed=1")
            ctx["form"] = form
    kids = [k for k in children_of(request.user, request.school)
            if klass.enrollments.filter(student=k, status=Status.ACTIVE).exists()]
    if kids:
        subs = {s.student_id: s for s in hw.submissions.filter(student__in=kids)}
        ctx["kids"] = [{"student": k, "sub": subs.get(k.pk)} for k in kids]
    return render(request, "learning/homework_detail.html", ctx)


@staff_required
def submission_mark(request, pk):
    sub = get_object_or_404(Submission.objects.select_related("homework__school_class", "student"), pk=pk,
                            homework__school_class__school=request.school)
    hw = sub.homework
    require(can_manage_class(request.user, hw.school_class))
    form = forms.MarkForm(request.POST or None, max_mark=hw.max_mark,
                          initial={"mark": sub.mark, "teacher_comment": sub.teacher_comment})
    if request.method == "POST" and form.is_valid():
        if hw.max_mark:
            sub.mark = form.cleaned_data["mark"]
        sub.teacher_comment = form.cleaned_data["teacher_comment"]
        sub.state = Submission.State.RETURNED
        sub.marked_by, sub.marked_at = request.user, timezone.now()
        sub.save()
        result = f" {sub.mark:g}/{hw.max_mark}" if hw.max_mark and sub.mark is not None else ""
        notify_student_and_family(sub.student, request.school, "homework_marked",
                                  f"{hw.title} has been marked{result}", hw.get_absolute_url())
        messages.success(request, f"Marked and returned to {sub.student.first_name}.")
        nxt = Submission.objects.filter(homework=hw, state=Submission.State.SUBMITTED).exclude(pk=sub.pk).first()
        return redirect("learning:submission_mark", pk=nxt.pk) if nxt else redirect(hw)
    return render(request, "learning/submission_mark.html", {"sub": sub, "hw": hw, "form": form})


@staff_required
def marking(request):
    classes = SchoolClass.objects.filter(school=request.school)
    if "admin" not in request.roles:
        classes = classes.filter(teachers=request.user)
    waiting = (Submission.objects.filter(homework__school_class__in=classes, state=Submission.State.SUBMITTED)
               .select_related("student", "homework__school_class").order_by("submitted_at"))
    from assessments.models import Attempt
    attempts = (Attempt.objects.filter(exam__school_class__in=classes, needs_marking=True, submitted_at__isnull=False)
                .select_related("student", "exam__school_class").order_by("submitted_at"))
    return render(request, "learning/marking.html", {"waiting": waiting, "attempts": attempts})


@school_required
def library(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_view_class(request.user, klass))
    manage = can_manage_class(request.user, klass)
    items = LibraryItem.objects.filter(school_class=klass).prefetch_related("topics")
    topic = request.GET.get("topic")
    if topic:
        items = items.filter(topics__pk=topic)
    q = request.GET.get("q", "").strip()
    if q:
        items = items.filter(Q(title__icontains=q) | Q(description__icontains=q))
    form = None
    if manage:
        form = forms.LibraryItemForm(request.POST or None, request.FILES or None, school_class=klass)
        if request.method == "POST" and form.is_valid():
            item = form.save(commit=False)
            item.school_class, item.created_by = klass, request.user
            if item.file:
                item.original_name = item.file.name[:255]
                item.capture_file_meta()
            item.save()
            form.save_m2m()
            notify([s for s in klass.active_students()], request.school, "library_added",
                   f"New in the {klass.subject} library: {item.title}", f"/classes/{klass.pk}/library/", email=False)
            messages.success(request, "Added to the library.")
            return redirect("learning:library", pk=klass.pk)
    return render(request, "learning/library.html", {"klass": klass, "items": items, "manage": manage, "form": form,
                                                     "topics": klass.topics.all(), "q": q, "topic": topic})


@require_POST
@staff_required
def library_delete(request, pk):
    item = get_object_or_404(LibraryItem, pk=pk, school_class__school=request.school)
    require(can_manage_class(request.user, item.school_class))
    klass_pk = item.school_class_id
    if item.file:
        item.file.delete(save=False)
    item.delete()
    messages.success(request, "Removed from the library.")
    return redirect("learning:library", pk=klass_pk)


@school_required
def homework_sheet_pdf(request, pk):
    from core.pdf import homework_sheet
    hw = get_object_or_404(Homework.objects.select_related("school_class__school"), pk=pk,
                           school_class__school=request.school)
    require(can_view_class(request.user, hw.school_class))
    return homework_sheet(hw)


@school_required
def submission_pdf(request, pk):
    from core.pdf import submission_pdf as make
    sub = get_object_or_404(Submission.objects.select_related("homework__school_class__school", "student"), pk=pk,
                            homework__school_class__school=request.school)
    require(request.user.pk == sub.student_id or can_manage_class(request.user, sub.homework.school_class) or
            is_guardian_of(request.user, sub.student, request.school))
    return make(sub)
