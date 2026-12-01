"""Fees and payments. Every amount belongs to one school, one student and one currency (Zimbabwean schools
commonly bill in USD and ZiG), so balances are always shown per currency, never converted."""
import os
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse

from schools.models import School, Term

User = settings.AUTH_USER_MODEL


class Charge(models.Model):
    class Category(models.TextChoices):
        TUITION = "tuition", "School fees"
        LEVY = "levy", "Levy"
        TRIP = "trip", "Trip or excursion"
        ACTIVITY = "activity", "Sport or activity"
        UNIFORM = "uniform", "Uniform or books"
        EXAM = "exam", "Exam registration"
        OTHER = "other", "Other"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="charges")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="charges")
    title = models.CharField(max_length=160, help_text="e.g. Term 1 2027 school fees, Trip to Victoria Falls")
    category = models.CharField(max_length=10, choices=Category.choices, default=Category.TUITION)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=5, default="USD")
    due_date = models.DateField()
    term = models.ForeignKey(Term, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    notes = models.CharField(max_length=300, blank=True)
    batch = models.UUIDField(default=uuid.uuid4, help_text="Charges created together share a batch.")
    is_cancelled = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "pk"]

    def __str__(self):
        return f"{self.title}: {self.currency} {self.amount}"


def proof_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()[:10]
    return f"school-{instance.school_id}/payment-proofs/{uuid.uuid4().hex}{ext}"


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        ECOCASH = "ecocash", "EcoCash"
        BANK = "bank", "Bank transfer"
        ONLINE = "online", "Online payment"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the school to confirm"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Not confirmed"

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="payments")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=5, default="USD")
    method = models.CharField(max_length=8, choices=Method.choices)
    reference = models.CharField(max_length=120, blank=True,
                                 help_text="EcoCash transaction ID, bank reference or receipt book number")
    paid_on = models.DateField()
    for_charge = models.ForeignKey(Charge, null=True, blank=True, on_delete=models.SET_NULL, related_name="payments",
                                   help_text="Optional: what this payment is for")
    proof = models.FileField(upload_to=proof_path, blank=True)
    proof_size = models.PositiveBigIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    rejection_reason = models.CharField(max_length=300, blank=True)
    submitted_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    receipt_no = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_on", "-pk"]
        constraints = [models.UniqueConstraint(fields=["school", "receipt_no"], name="unique_receipt_per_school")]

    def __str__(self):
        return f"{self.currency} {self.amount} ({self.get_method_display()})"

    @property
    def receipt_label(self):
        return f"R{self.receipt_no:06d}" if self.receipt_no else ""

    def get_absolute_url(self):
        return reverse("fees:payment_detail", args=[self.pk])
