import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from .curricula import all_board_choices, country_choices

User = settings.AUTH_USER_MODEL
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_code(n=6):
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(n))


def new_token():
    return secrets.token_urlsafe(32)


class Role(models.TextChoices):
    ADMIN = "admin", "School admin"
    TEACHER = "teacher", "Teacher"
    STUDENT = "student", "Student"
    GUARDIAN = "guardian", "Parent / guardian"
    BURSAR = "bursar", "Bursar / accounts"


class Status(models.TextChoices):
    PENDING = "pending", "Waiting for approval"
    ACTIVE = "active", "Active"
    DECLINED = "declined", "Declined"
    REMOVED = "removed", "Removed"


class School(models.Model):
    class Hosting(models.TextChoices):
        AFRIHOST = "cloud_afrihost", "PledgePoint cloud (Afrihost)"
        AWS = "cloud_aws", "PledgePoint cloud (Amazon Web Services)"
        ON_PREMISE = "on_premise", "School's own server"

    name = models.CharField(max_length=160)
    code = models.CharField(max_length=6, unique=True, default=new_code,
                            help_text="Shared with families so they can ask to join.")
    country = models.CharField(max_length=2, choices=country_choices(enabled_only=False), default="ZW")
    offers_zimsec = models.BooleanField("Offers ZIMSEC", default=True)
    offers_cambridge = models.BooleanField("Offers Cambridge", default=False)
    town = models.CharField(max_length=80, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    show_class_average = models.BooleanField(default=True)
    show_class_position = models.BooleanField(
        default=False, help_text="Show students and guardians their position in class (e.g. 5th of 40).")
    hosting = models.CharField(max_length=20, choices=Hosting.choices, default=Hosting.AFRIHOST)
    # Fees and payments
    currencies = models.CharField(max_length=40, default="USD",
                                  help_text="Currencies this school bills in, comma separated, e.g. USD,ZiG")
    students_see_fees = models.BooleanField(default=True, help_text="Students can see their own fees statement.")
    ecocash_details = models.CharField("EcoCash payment details", max_length=200, blank=True,
                                       help_text="e.g. Merchant code 123456, name shown: PLEDGE HIGH SCHOOL")
    bank_details = models.TextField(blank=True, help_text="Bank, account name, account number, branch, reference to use")
    cash_details = models.CharField("Cash payments", max_length=200, blank=True,
                                    help_text="e.g. Bursar's office, Monday to Friday 08:00 to 15:00")
    online_payment_link = models.URLField(blank=True,
                                          help_text="Link to the school's own online payment page, if it has one")
    is_sample = models.BooleanField(default=False, help_text="Demo data, not a real school.")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def boards(self):
        out = []
        if self.offers_zimsec:
            out.append(("ZIMSEC", "ZIMSEC"))
        if self.offers_cambridge:
            out.append(("CAMBRIDGE", "Cambridge International"))
        return out

    def currency_list(self):
        return [c.strip() for c in self.currencies.split(",") if c.strip()] or ["USD"]

    def grade_for(self, percent):
        if percent is None:
            return ""
        for band in self.grade_bands.order_by("-min_percent"):
            if percent >= band.min_percent:
                return band.label
        return ""


class GradeBand(models.Model):
    """The school's own grading scale for internal tests (e.g. A from 75%). Set by the school."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="grade_bands")
    label = models.CharField(max_length=10)
    min_percent = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["-min_percent"]

    def __str__(self):
        return f"{self.label} ≥ {self.min_percent}%"


class Term(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="terms")
    name = models.CharField(max_length=60, help_text="e.g. Term 3 2026")
    starts_on = models.DateField()
    ends_on = models.DateField()

    class Meta:
        ordering = ["-starts_on"]

    def __str__(self):
        return self.name


class Membership(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=10, choices=Role.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "school", "role")]

    def __str__(self):
        return f"{self.user} · {self.get_role_display()} · {self.school}"


class SchoolClass(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="classes")
    name = models.CharField(max_length=120, help_text="e.g. Form 3 Blue Mathematics")
    level = models.CharField(max_length=40, help_text="e.g. Form 3, Grade 7, Year 10")
    subject = models.CharField(max_length=80)
    board = models.CharField(max_length=12, choices=all_board_choices(), default="ZIMSEC")
    teachers = models.ManyToManyField(User, related_name="teaching_classes", blank=True)
    code = models.CharField(max_length=6, unique=True, default=new_code,
                            help_text="Students and guardians use this to ask to join the class.")
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["level", "name"]
        verbose_name_plural = "classes"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("schools:class_detail", args=[self.pk])

    def active_students(self):
        from accounts.models import User as U
        return U.objects.filter(enrollments__school_class=self, enrollments__status=Status.ACTIVE).distinct()


class Topic(models.Model):
    """A syllabus topic for one class, entered by the teacher (never pre-filled by PledgePoint)."""
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="topics")
    name = models.CharField(max_length=120)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        unique_together = [("school_class", "name")]

    def __str__(self):
        return self.name


class Enrollment(models.Model):
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="enrollments")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="enrollments")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("school_class", "student")]


class GuardianLink(models.Model):
    """The Family Circle: any number of guardians can follow one student (mum in Johannesburg,
    dad in Leeds, grandmother in Gweru)."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="guardian_links")
    guardian = models.ForeignKey(User, on_delete=models.CASCADE, related_name="children_links")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="guardian_links")
    relationship = models.CharField(max_length=40, blank=True, help_text="e.g. Mother, Uncle, Grandmother")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("school", "guardian", "student")]


class Invite(models.Model):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="invites")
    email = models.EmailField()
    role = models.CharField(max_length=10, choices=Role.choices)
    school_class = models.ForeignKey(SchoolClass, null=True, blank=True, on_delete=models.CASCADE,
                                     related_name="invites")
    student = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE, related_name="+",
                                help_text="For guardian invites: the child they will follow.")
    relationship = models.CharField(max_length=40, blank=True)
    token = models.CharField(max_length=64, unique=True, default=new_token)
    invited_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def save(self, *args, **kwargs):
        if not self.expires_at:
            self.expires_at = timezone.now() + timedelta(days=14)
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def is_usable(self):
        return self.accepted_at is None and self.expires_at > timezone.now()

    def get_absolute_url(self):
        return reverse("accounts:accept_invite", args=[self.token])
