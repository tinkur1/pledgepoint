from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from schools.models import SchoolClass, Term, Topic

User = settings.AUTH_USER_MODEL


class Exam(models.Model):
    class Kind(models.TextChoices):
        PRACTICE = "practice", "Practice paper"
        CLASS_MOCK = "class_mock", "Class mock exam"
        TERM = "term", "End-of-term exam"

    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="exams")
    term = models.ForeignKey(Term, null=True, blank=True, on_delete=models.SET_NULL, related_name="exams")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=160)
    instructions = models.TextField(blank=True)
    time_limit_minutes = models.PositiveIntegerField(null=True, blank=True,
                                                     help_text="Leave blank for no time limit.")
    opens_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True)
    out_of = models.PositiveIntegerField(null=True, blank=True,
                                         help_text="Term exams written on paper: total marks.")
    is_published = models.BooleanField(default=False, help_text="Students can see and take it.")
    results_released = models.BooleanField(default=False)
    released_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("assessments:exam_detail", args=[self.pk])

    @property
    def is_online(self):
        return self.kind in (self.Kind.PRACTICE, self.Kind.CLASS_MOCK)

    @property
    def total_marks(self):
        if self.kind == self.Kind.TERM and self.out_of:
            return self.out_of
        return sum(q.marks for q in self.questions.all())

    def is_open(self, now=None):
        now = now or timezone.now()
        if not self.is_published:
            return False
        if self.opens_at and now < self.opens_at:
            return False
        if self.closes_at and now > self.closes_at:
            return False
        return True


class Question(models.Model):
    class Type(models.TextChoices):
        MCQ = "mcq", "Multiple choice (marked automatically)"
        SHORT = "short", "Short answer (marked automatically if it matches)"
        WRITTEN = "written", "Written answer (teacher marks)"

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="questions")
    order = models.PositiveIntegerField(default=0)
    type = models.CharField(max_length=8, choices=Type.choices, default=Type.MCQ)
    prompt = models.TextField()
    marks = models.PositiveIntegerField(default=1)
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="questions")
    accepted_answers = models.TextField(
        blank=True, help_text="Short answer: one accepted answer per line (not case-sensitive).")
    explanation = models.TextField(blank=True, help_text="Shown after a practice attempt.")

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.prompt[:60]

    def accepted_list(self):
        return [a.strip().lower() for a in self.accepted_answers.splitlines() if a.strip()]


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField(max_length=300)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "pk"]

    def __str__(self):
        return self.text


class Attempt(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="attempts")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attempts")
    started_at = models.DateTimeField(default=timezone.now)
    submitted_at = models.DateTimeField(null=True, blank=True)
    score = models.DecimalField(max_digits=7, decimal_places=1, default=Decimal("0"))
    max_score = models.PositiveIntegerField(default=0)
    needs_marking = models.BooleanField(default=False)
    is_late = models.BooleanField(default=False, help_text="Handed in after the time limit or closing time.")

    class Meta:
        ordering = ["-started_at"]

    @property
    def percent(self):
        if not self.max_score:
            return None
        return round(float(self.score) / self.max_score * 100)

    @property
    def deadline(self):
        """The earlier of the time limit and (class mocks) the paper's closing time."""
        options = []
        if self.exam.time_limit_minutes:
            options.append(self.started_at + timedelta(minutes=self.exam.time_limit_minutes))
        if self.exam.kind == Exam.Kind.CLASS_MOCK and self.exam.closes_at:
            options.append(self.exam.closes_at)
        return min(options) if options else None

    def recalculate(self):
        answers = list(self.answers.select_related("question"))
        self.score = sum((a.awarded or Decimal("0")) for a in answers)
        self.max_score = self.exam.total_marks
        self.needs_marking = any(a.awarded is None for a in answers)


class Answer(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    choice = models.ForeignKey(Choice, null=True, blank=True, on_delete=models.SET_NULL)
    text = models.TextField(blank=True)
    awarded = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True,
                                  help_text="Empty until marked (written answers).")
    feedback = models.TextField(blank=True)

    class Meta:
        unique_together = [("attempt", "question")]

    @property
    def is_correct(self):
        return self.awarded is not None and self.awarded >= self.question.marks


class ExamResult(models.Model):
    """The official result of a class mock or term exam for one student, with the teacher's
    'areas of improvement'. Students and guardians only see it once the exam's results are released."""
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="results")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="exam_results")
    mark = models.DecimalField(max_digits=7, decimal_places=1, null=True, blank=True)
    out_of = models.PositiveIntegerField(default=0)
    improvement_topics = models.ManyToManyField(Topic, blank=True, related_name="+")
    improvement_comment = models.TextField(blank=True)
    absent = models.BooleanField(default=False)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("exam", "student")]

    @property
    def percent(self):
        if self.mark is None or not self.out_of:
            return None
        return round(float(self.mark) / self.out_of * 100)
