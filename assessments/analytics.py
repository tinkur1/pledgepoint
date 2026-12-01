"""Progress, topic analysis and Fix-It Plans. Rule-based and explainable: every flagged topic comes either
from the teacher ('areas of improvement') or from the student's own marked answers. No AI involved."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q

from learning.models import LibraryItem

from .models import Answer, Exam, ExamResult, Question

WEAK_BELOW = 0.60       # under 60% on a topic counts as weak...
MIN_MARKS = 3           # ...once at least 3 marks' worth of questions have been answered
MASTERED_AT = 0.75      # 75%+ in practice after the flag counts as mastered
MASTERY_MIN_MARKS = 3


def visible_results(student, school_class, staff=False):
    qs = ExamResult.objects.filter(student=student, exam__school_class=school_class).select_related("exam")
    if not staff:
        qs = qs.filter(exam__results_released=True)
    return qs.order_by("exam__released_at", "exam__created_at")


def _answers(student, school_class, staff=False, since=None, practice_only=False):
    qs = Answer.objects.filter(attempt__student=student, attempt__exam__school_class=school_class,
                               attempt__submitted_at__isnull=False, awarded__isnull=False,
                               question__topic__isnull=False).select_related("question__topic")
    if practice_only:
        qs = qs.filter(attempt__exam__kind=Exam.Kind.PRACTICE)
    elif not staff:
        qs = qs.filter(Q(attempt__exam__kind=Exam.Kind.PRACTICE) |
                       Q(attempt__exam__kind=Exam.Kind.CLASS_MOCK, attempt__exam__results_released=True))
    if since:
        qs = qs.filter(attempt__submitted_at__gte=since)
    return qs


def topic_accuracy(student, school_class, staff=False, since=None, practice_only=False):
    got, out = defaultdict(Decimal), defaultdict(int)
    topics = {}
    for a in _answers(student, school_class, staff, since, practice_only):
        t = a.question.topic
        topics[t.pk] = t
        got[t.pk] += a.awarded
        out[t.pk] += a.question.marks
    rows = []
    for pk, t in topics.items():
        rows.append({"topic": t, "got": got[pk], "out_of": out[pk],
                     "ratio": float(got[pk]) / out[pk] if out[pk] else None})
    rows.sort(key=lambda r: (r["ratio"] if r["ratio"] is not None else 1, r["topic"].name))
    return rows


def fixit_plan(student, school_class, staff=False):
    results = list(visible_results(student, school_class, staff))
    latest = results[-1] if results else None
    flagged = {}
    if latest:
        for t in latest.improvement_topics.all():
            flagged[t.pk] = (t, "teacher", latest)
    for row in topic_accuracy(student, school_class, staff):
        if row["out_of"] >= MIN_MARKS and row["ratio"] is not None and row["ratio"] < WEAK_BELOW:
            flagged.setdefault(row["topic"].pk, (row["topic"], "answers", row))
    since = latest.exam.released_at if latest and latest.exam.released_at else None
    practice = {r["topic"].pk: r for r in topic_accuracy(student, school_class, staff, since=since, practice_only=True)}
    items = []
    for pk, (topic, source, info) in flagged.items():
        p = practice.get(pk)
        mastered = bool(p and p["out_of"] >= MASTERY_MIN_MARKS and p["ratio"] is not None and p["ratio"] >= MASTERED_AT)
        practice_papers = Exam.objects.filter(school_class=school_class, kind=Exam.Kind.PRACTICE, is_published=True,
                                              questions__topic=topic).distinct()[:3]
        items.append({
            "topic": topic,
            "source": source,
            "comment": latest.improvement_comment if source == "teacher" and latest else "",
            "ratio": None if source == "teacher" else info["ratio"],
            "practice": p,
            "mastered": mastered,
            "library": LibraryItem.objects.filter(school_class=school_class, topics=topic)[:3],
            "papers": practice_papers,
        })
    items.sort(key=lambda i: (i["mastered"], i["topic"].name))
    return items


def class_position(result):
    """Position among students with a mark in the same exam (ties share a place)."""
    if result.mark is None:
        return None, 0
    marks = list(ExamResult.objects.filter(exam=result.exam, mark__isnull=False, absent=False)
                 .values_list("mark", flat=True))
    better = sum(1 for m in marks if m > result.mark)
    return better + 1, len(marks)


def class_average(exam):
    rows = list(ExamResult.objects.filter(exam=exam, mark__isnull=False, absent=False).values_list("mark", "out_of"))
    pcts = [float(m) / o * 100 for m, o in rows if o]
    return round(sum(pcts) / len(pcts)) if pcts else None


def subject_progress(student, school_class, staff=False, show_position=False, show_average=True):
    timeline = []
    for r in visible_results(student, school_class, staff):
        pos, of = class_position(r) if show_position else (None, 0)
        timeline.append({"result": r, "exam": r.exam, "percent": None if r.absent else r.percent,
                         "position": pos, "of": of,
                         "average": class_average(r.exam) if show_average else None})
    return timeline


def exam_topic_summary(exam):
    """For teachers: which topics the class got wrong in this paper."""
    got, out, names = defaultdict(Decimal), defaultdict(int), {}
    for a in Answer.objects.filter(attempt__exam=exam, attempt__submitted_at__isnull=False, awarded__isnull=False,
                                   question__topic__isnull=False).select_related("question__topic"):
        t = a.question.topic
        names[t.pk] = t.name
        got[t.pk] += a.awarded
        out[t.pk] += a.question.marks
    rows = [{"name": names[k], "percent": round(float(got[k]) / out[k] * 100) if out[k] else None} for k in names]
    return sorted(rows, key=lambda r: r["percent"] if r["percent"] is not None else 100)
