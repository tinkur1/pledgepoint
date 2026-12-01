import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from comms.services import notify, notify_student_and_family
from core import csvsafe
from core.access import (can_manage_class, can_view_class, can_view_student, children_of, is_guardian_of,
                         is_staff_of_student, is_student_in, require, student_classes, visible_classes)
from core.decorators import school_required, staff_required
from schools.models import SchoolClass, Status, Topic

from . import analytics, forms
from .models import Answer, Attempt, Choice, Exam, ExamResult, Question

GRACE = timedelta(minutes=2)


def _exam(request, pk):
    exam = get_object_or_404(Exam.objects.select_related("school_class"), pk=pk, school_class__school=request.school)
    require(can_view_class(request.user, exam.school_class))
    return exam


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def auto_mark(answer):
    q = answer.question
    if q.type == Question.Type.MCQ:
        answer.awarded = Decimal(q.marks) if answer.choice and answer.choice.is_correct else Decimal("0")
    elif q.type == Question.Type.SHORT:
        answer.awarded = Decimal(q.marks) if _norm(answer.text) in [_norm(a) for a in q.accepted_list()] else Decimal("0")
    else:
        answer.awarded = None


def sync_result(attempt):
    """Class mock: the attempt's score becomes the (unreleased) official result once fully marked."""
    if attempt.exam.kind != Exam.Kind.CLASS_MOCK or attempt.needs_marking:
        return
    res, _ = ExamResult.objects.get_or_create(exam=attempt.exam, student=attempt.student)
    if res.updated_by_id:  # the teacher has entered or corrected this result by hand: theirs stands
        return
    res.mark, res.out_of = attempt.score, attempt.max_score
    res.save()


# ---------------------------------------------------------------- teacher: papers and questions
@staff_required
def exam_create(request, pk):
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    form = forms.ExamForm(request.POST or None, school=request.school,
                          initial={"kind": request.GET.get("kind", Exam.Kind.PRACTICE)})
    if request.method == "POST" and form.is_valid():
        exam = form.save(commit=False)
        exam.school_class, exam.created_by = klass, request.user
        if exam.kind == Exam.Kind.TERM:
            exam.is_published = True
        exam.save()
        messages.success(request, "Paper created." + (" Now add questions." if exam.is_online else
                                                       " Enter marks and comments when the papers are marked."))
        return redirect(exam)
    return render(request, "assessments/exam_form.html", {"form": form, "klass": klass})


@staff_required
def exam_edit(request, pk):
    exam = _exam(request, pk)
    require(can_manage_class(request.user, exam.school_class))
    form = forms.ExamForm(request.POST or None, instance=exam, school=request.school)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect(exam)
    return render(request, "assessments/exam_form.html", {"form": form, "klass": exam.school_class, "exam": exam})


@staff_required
def question_form(request, pk, qpk=None):
    exam = _exam(request, pk)
    require(can_manage_class(request.user, exam.school_class) and exam.is_online)
    q = get_object_or_404(Question, pk=qpk, exam=exam) if qpk else None
    if q is None and exam.attempts.filter(submitted_at__isnull=False).exists() and exam.kind == Exam.Kind.CLASS_MOCK:
        messages.error(request, "Students have already sat this mock, so questions can't be added.")
        return redirect(exam)
    if q is not None and exam.kind == Exam.Kind.CLASS_MOCK and exam.attempts.filter(submitted_at__isnull=False).exists():
        messages.error(request, "Students have already sat this mock, so its questions can't be changed.")
        return redirect(exam)
    form = forms.QuestionForm(request.POST or None, instance=q, school_class=exam.school_class,
                              initial={"type": request.GET.get("type", Question.Type.MCQ)} if not q else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            question = form.save(commit=False)
            question.exam = exam
            if not q:
                question.order = exam.questions.count() + 1
            question.save()
            # Options are updated in place, so answers already given keep pointing at their option.
            existing = list(question.choices.all())
            wanted = form.options() if question.type == Question.Type.MCQ else []
            for i, (text, correct) in enumerate(wanted):
                if i < len(existing):
                    ch = existing[i]
                    ch.text, ch.is_correct, ch.order = text, correct, i
                    ch.save()
                else:
                    Choice.objects.create(question=question, text=text, is_correct=correct, order=i)
            for ch in existing[len(wanted):]:
                ch.delete()
        if "another" in request.POST:
            return redirect("assessments:question_add", pk=exam.pk)
        return redirect(exam)
    return render(request, "assessments/question_form.html", {"form": form, "exam": exam, "question": q})


@require_POST
@staff_required
def question_delete(request, pk, qpk):
    exam = _exam(request, pk)
    require(can_manage_class(request.user, exam.school_class))
    if exam.attempts.filter(submitted_at__isnull=False).exists() and exam.kind == Exam.Kind.CLASS_MOCK:
        messages.error(request, "Students have already sat this mock, so questions can't be removed.")
    else:
        Question.objects.filter(pk=qpk, exam=exam).delete()
    return redirect(exam)


@require_POST
@staff_required
def exam_publish(request, pk):
    exam = _exam(request, pk)
    require(can_manage_class(request.user, exam.school_class))
    if exam.is_online and not exam.questions.exists():
        messages.error(request, "Add at least one question first.")
        return redirect(exam)
    exam.is_published = not exam.is_published
    exam.save(update_fields=["is_published"])
    if exam.is_published:
        when = f" Opens {timezone.localtime(exam.opens_at):%a %d %b %H:%M}." if exam.opens_at else ""
        for st in exam.school_class.active_students():
            notify([st], request.school, "exam_published", f"{exam.get_kind_display()} in {exam.school_class.subject}: {exam.title}.{when}",
                   exam.get_absolute_url(), about_student=st, email=exam.kind == Exam.Kind.CLASS_MOCK)
        messages.success(request, "Published. Students can see it now.")
    else:
        messages.success(request, "Hidden from students.")
    return redirect(exam)


@school_required
def exam_detail(request, pk):
    exam = _exam(request, pk)
    klass = exam.school_class
    manage = can_manage_class(request.user, klass)
    if not manage and not exam.is_published:
        raise Http404
    ctx = {"exam": exam, "klass": klass, "manage": manage, "questions": exam.questions.prefetch_related("choices")
           .select_related("topic") if manage else None, "now": timezone.now()}
    if manage:
        attempts = exam.attempts.filter(submitted_at__isnull=False)
        ctx["n_attempts"] = attempts.count()
        ctx["n_students"] = klass.active_students().count()
        ctx["to_mark"] = attempts.filter(needs_marking=True).count()
        ctx["topic_summary"] = analytics.exam_topic_summary(exam)
        ctx["average"] = analytics.class_average(exam)
    if is_student_in(request.user, klass):
        mine = exam.attempts.filter(student=request.user).order_by("-started_at")
        ctx["my_attempts"] = mine
        ctx["open_attempt"] = mine.filter(submitted_at__isnull=True).first()
        ctx["my_result"] = ExamResult.objects.filter(exam=exam, student=request.user).first() \
            if exam.results_released else None
        ctx["can_start"] = exam.is_open() and exam.is_online and (
            exam.kind == Exam.Kind.PRACTICE or not mine.filter(submitted_at__isnull=False).exists())
        ctx["just_handed"] = request.GET.get("handed") == "1"
    kids = [k for k in children_of(request.user, request.school)
            if klass.enrollments.filter(student=k, status=Status.ACTIVE).exists()]
    if kids:
        ctx["kids"] = [{"student": k,
                        "result": ExamResult.objects.filter(exam=exam, student=k).first() if exam.results_released else None,
                        "attempts": exam.attempts.filter(student=k, submitted_at__isnull=False).count()} for k in kids]
    return render(request, "assessments/exam_detail.html", ctx)


# ---------------------------------------------------------------- students: taking a paper
@school_required
def take(request, pk):
    exam = _exam(request, pk)
    require(is_student_in(request.user, exam.school_class) and exam.is_online)
    attempt = exam.attempts.filter(student=request.user, submitted_at__isnull=True).first()
    if attempt is None:
        if not exam.is_open():
            messages.error(request, "This paper isn't open right now.")
            return redirect(exam)
        if exam.kind == Exam.Kind.CLASS_MOCK and exam.attempts.filter(student=request.user).exists():
            messages.info(request, "You've already sat this mock.")
            return redirect(exam)
        if request.method != "POST":
            return render(request, "assessments/take_start.html", {"exam": exam})
        attempt = Attempt.objects.create(exam=exam, student=request.user, max_score=exam.total_marks)
        return redirect("assessments:take", pk=exam.pk)

    questions = list(exam.questions.prefetch_related("choices"))
    if request.method == "POST" and request.POST.get("submit_paper"):
        late = attempt.deadline and timezone.now() > attempt.deadline + GRACE
        with transaction.atomic():
            for q in questions:
                ans, _ = Answer.objects.get_or_create(attempt=attempt, question=q)
                if q.type == Question.Type.MCQ:
                    cid = request.POST.get(f"q{q.pk}")
                    ans.choice = next((c for c in q.choices.all() if str(c.pk) == cid), None)
                else:
                    ans.text = request.POST.get(f"q{q.pk}", "")[:5000]
                auto_mark(ans)
                ans.save()
            attempt.submitted_at = timezone.now()
            attempt.is_late = bool(late)
            attempt.recalculate()
            attempt.save()
            sync_result(attempt)
        if attempt.needs_marking:
            notify(exam.school_class.teachers.all(), request.school, "attempt_to_mark",
                   f"{request.user} finished {exam.title}: written answers to mark", "/marking/", email=False)
        if late:
            messages.info(request, "Handed in after the time limit. Your teacher can see that it was late.")
        if exam.kind == Exam.Kind.PRACTICE:
            return redirect("assessments:attempt_result", pk=attempt.pk)
        return redirect(f"{exam.get_absolute_url()}?handed=1")
    return render(request, "assessments/take.html", {"exam": exam, "attempt": attempt, "questions": questions})


def _can_see_attempt(request, attempt):
    exam = attempt.exam
    if can_manage_class(request.user, exam.school_class):
        return True
    if not can_view_student(request.user, attempt.student, request.school):
        return False
    return exam.kind == Exam.Kind.PRACTICE or exam.results_released


@school_required
def attempt_result(request, pk):
    attempt = get_object_or_404(Attempt.objects.select_related("exam__school_class", "student"), pk=pk,
                                exam__school_class__school=request.school, submitted_at__isnull=False)
    require(_can_see_attempt(request, attempt))
    answers = {a.question_id: a for a in attempt.answers.select_related("choice")}
    rows = [{"q": q, "a": answers.get(q.pk), "correct": [c for c in q.choices.all() if c.is_correct]}
            for q in attempt.exam.questions.prefetch_related("choices").select_related("topic")]
    weak = [r for r in analytics.topic_accuracy(attempt.student, attempt.exam.school_class,
                                                staff=can_manage_class(request.user, attempt.exam.school_class))
            if r["ratio"] is not None and r["ratio"] < analytics.WEAK_BELOW][:3]
    return render(request, "assessments/attempt_result.html", {"attempt": attempt, "exam": attempt.exam, "rows": rows,
                                                               "weak": weak})


@staff_required
def attempt_mark(request, pk):
    attempt = get_object_or_404(Attempt.objects.select_related("exam__school_class", "student"), pk=pk,
                                exam__school_class__school=request.school, submitted_at__isnull=False)
    require(can_manage_class(request.user, attempt.exam.school_class))
    written = list(attempt.answers.filter(question__type=Question.Type.WRITTEN).select_related("question"))
    errors = []
    if request.method == "POST":
        for a in written:
            raw = request.POST.get(f"a{a.pk}", "").strip()
            fb = request.POST.get(f"f{a.pk}", "")[:2000]
            if raw == "":
                a.feedback = fb
                continue
            try:
                val = Decimal(raw)
                ok = val.is_finite() and 0 <= val <= a.question.marks
            except (InvalidOperation, ValueError):
                ok = False
            if not ok:
                errors.append(f"Question {a.question.order}: enter a mark from 0 to {a.question.marks}.")
                continue
            a.awarded, a.feedback = val, fb
        if not errors:
            with transaction.atomic():
                for a in written:
                    a.save()
                attempt.recalculate()
                attempt.save()
                sync_result(attempt)
        if not errors:
            if attempt.exam.kind == Exam.Kind.PRACTICE and not attempt.needs_marking:
                notify_student_and_family(attempt.student, request.school, "practice_marked",
                                          f"{attempt.exam.title}: written answers marked",
                                          f"/attempts/{attempt.pk}/", email=False)
            messages.success(request, "Marks saved.")
            return redirect("learning:marking")
    return render(request, "assessments/attempt_mark.html", {"attempt": attempt, "written": written, "errors": errors})


# ---------------------------------------------------------------- results and release
@staff_required
def results_entry(request, pk):
    exam = _exam(request, pk)
    require(can_manage_class(request.user, exam.school_class) and exam.kind != Exam.Kind.PRACTICE)
    klass = exam.school_class
    students = list(klass.active_students())
    topics = list(klass.topics.all())
    existing = {r.student_id: r for r in ExamResult.objects.filter(exam=exam).prefetch_related("improvement_topics")}
    attempts = {a.student_id: a for a in exam.attempts.filter(submitted_at__isnull=False)}
    out_of = exam.total_marks
    errors = []
    if request.method == "POST":
        with transaction.atomic():
            for st in students:
                res = existing.get(st.pk) or ExamResult(exam=exam, student=st)
                absent = request.POST.get(f"absent_{st.pk}") == "on"
                raw = request.POST.get(f"mark_{st.pk}", "").strip()
                mark = None
                if raw and not absent:
                    try:
                        mark = Decimal(raw)
                        if not mark.is_finite() or mark < 0 or (out_of and mark > out_of):
                            raise ValueError
                    except (InvalidOperation, ValueError):
                        errors.append(f"{st}: the mark must be a number between 0 and {out_of}.")
                        continue
                res.mark, res.absent, res.out_of = mark, absent, out_of
                res.improvement_comment = request.POST.get(f"comment_{st.pk}", "")[:2000]
                res.updated_by = request.user
                res.save()
                ids = [int(i) for i in request.POST.getlist(f"topics_{st.pk}") if i.isdigit()]
                res.improvement_topics.set([t for t in topics if t.pk in ids])
                existing[st.pk] = res
            if errors:
                transaction.set_rollback(True)
        if not errors:
            messages.success(request, "Results saved." + ("" if exam.results_released else
                                                          " Students and families see them once you release."))
            return redirect("assessments:results_entry", pk=exam.pk)
    if errors:  # show exactly what the teacher typed, so nothing has to be entered twice
        existing = {r.student_id: r for r in ExamResult.objects.filter(exam=exam)}
    rows = []
    for st in students:
        r = existing.get(st.pk)
        a = attempts.get(st.pk)
        if errors:
            P = request.POST
            rows.append({"student": st, "result": r, "attempt": a, "mark": P.get(f"mark_{st.pk}", ""),
                         "absent": P.get(f"absent_{st.pk}") == "on", "comment": P.get(f"comment_{st.pk}", ""),
                         "topic_ids": {int(i) for i in P.getlist(f"topics_{st.pk}") if i.isdigit()}})
            continue
        rows.append({"student": st, "result": r, "attempt": a,
                     "mark": r.mark if r and r.mark is not None else (a.score if a and not a.needs_marking else ""),
                     "absent": bool(r and r.absent), "comment": r.improvement_comment if r else "",
                     "topic_ids": {t.pk for t in r.improvement_topics.all()} if r else set()})
    return render(request, "assessments/results_entry.html", {"exam": exam, "klass": klass, "rows": rows,
                                                              "topics": topics, "out_of": out_of, "errors": errors})


@require_POST
@staff_required
def release(request, pk):
    exam = _exam(request, pk)
    require(can_manage_class(request.user, exam.school_class) and exam.kind != Exam.Kind.PRACTICE)
    if exam.results_released:
        return redirect(exam)
    now = timezone.now()
    if exam.kind == Exam.Kind.CLASS_MOCK:
        if exam.attempts.filter(needs_marking=True).exists():
            messages.error(request, "Some written answers still need marking.")
            return redirect(exam)
        sitting = exam.attempts.filter(submitted_at__isnull=True).count()
        if sitting:
            messages.error(request, f"{sitting} student(s) are still sitting this mock. Release once they've handed in.")
            return redirect(exam)
        # Releasing closes the mock, so nobody can sit it after the answers are visible.
        if not exam.closes_at or exam.closes_at > now:
            exam.closes_at = now
    exam.results_released, exam.released_at = True, now
    exam.save(update_fields=["results_released", "released_at", "closes_at"])
    n = 0
    for res in ExamResult.objects.filter(exam=exam).select_related("student"):
        notify_student_and_family(res.student, request.school, "results_released",
                                  f"Results are out: {exam.title} ({exam.school_class.subject})",
                                  f"/progress/?student={res.student_id}&class={exam.school_class_id}")
        n += 1
    messages.success(request, f"Results released to {n} student(s) and their families.")
    return redirect(exam)


# ---------------------------------------------------------------- progress
def _progress_student(request):
    """Whose progress: the student themself, a guardian's chosen child, or any student a teacher can see."""
    sid = request.GET.get("student")
    if sid:
        student = get_object_or_404(User, pk=sid)
        require(can_view_student(request.user, student, request.school))
        return student
    if "student" in request.roles:
        return request.user
    kids = list(children_of(request.user, request.school))
    if kids:
        return kids[0]
    return None


@school_required
def progress(request):
    student = _progress_student(request)
    kids = list(children_of(request.user, request.school))
    if student is None:
        if request.roles & {"teacher", "admin"}:
            return render(request, "assessments/progress_pick.html", {"classes": visible_classes(request.user, request.school)})
        return render(request, "assessments/progress.html", {"student": None, "kids": kids})
    staff = bool(request.roles & {"teacher", "admin"}) and student.pk != request.user.pk and \
        student not in kids
    school = request.school
    classes = list(student_classes(student, school))
    only = request.GET.get("class")
    if only and only.isdigit():
        classes = [c for c in classes if c.pk == int(only)] or classes
    subjects = []
    for c in classes:
        staff_c = staff and can_manage_class(request.user, c)
        timeline = analytics.subject_progress(student, c, staff=staff_c, show_position=school.show_class_position,
                                              show_average=school.show_class_average)
        latest = timeline[-1] if timeline else None
        subjects.append({
            "klass": c,
            "timeline": timeline,
            "spark": [t["percent"] for t in timeline],
            "latest": latest,
            "grade": school.grade_for(latest["percent"]) if latest and latest["percent"] is not None else "",
            "topics": analytics.topic_accuracy(student, c, staff=staff_c)[:6],
            "fixit": analytics.fixit_plan(student, c, staff=staff_c),
            "practice_count": Attempt.objects.filter(student=student, exam__school_class=c,
                                                     exam__kind=Exam.Kind.PRACTICE, submitted_at__isnull=False).count(),
        })
    return render(request, "assessments/progress.html", {"student": student, "subjects": subjects, "kids": kids,
                                                         "single": bool(only)})


@staff_required
def class_results(request, pk):
    """Teacher overview: every student's results for one class."""
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    exams = list(klass.exams.exclude(kind=Exam.Kind.PRACTICE).order_by("created_at"))
    results = {(r.exam_id, r.student_id): r for r in ExamResult.objects.filter(exam__in=exams)}
    rows = [{"student": s, "cells": [results.get((e.pk, s.pk)) for e in exams]} for s in klass.active_students()]
    return render(request, "assessments/class_results.html", {"klass": klass, "exams": exams, "rows": rows})


@school_required
def report_pdf(request, pk):
    """Report card PDF: released results, areas of improvement, attendance, activities and awards."""
    from core.pdf import report_card
    from schools.models import Term
    student = get_object_or_404(User, pk=pk)
    school = request.school
    require(student.pk == request.user.pk or is_guardian_of(request.user, student, school) or
            is_staff_of_student(request.user, student, school))
    term = None
    tid = request.GET.get("term", "")
    if tid.isdigit():
        term = get_object_or_404(Term, pk=int(tid), school=school)
    return report_card(student, school, term)


@staff_required
def class_results_csv(request, pk):
    import csv
    from django.http import HttpResponse
    klass = get_object_or_404(SchoolClass, pk=pk, school=request.school)
    require(can_manage_class(request.user, klass))
    exams = list(klass.exams.exclude(kind=Exam.Kind.PRACTICE).order_by("created_at"))
    results = {(r.exam_id, r.student_id): r for r in ExamResult.objects.filter(exam__in=exams)}
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="results-{klass.code}.csv"'
    w = csvsafe.writer(resp)
    w.writerow(["Student"] + [f"{e.title} (out of {e.total_marks})" for e in exams] +
               [f"{e.title} %" for e in exams] + ["Latest areas of improvement"])
    for st in klass.active_students().order_by("first_name", "last_name"):
        cells = [results.get((e.pk, st.pk)) for e in exams]
        latest = next((c for c in reversed(cells) if c and c.improvement_comment), None)
        w.writerow([str(st)] + ["Absent" if c and c.absent else (f"{c.mark:g}" if c and c.mark is not None else "")
                                for c in cells] +
                   [(c.percent if c and c.percent is not None else "") for c in cells] +
                   [latest.improvement_comment if latest else ""])
    return resp
