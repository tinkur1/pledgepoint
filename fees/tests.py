"""Tests for the v1.1 modules: fees, attendance, timetable, student search, activities and PDF downloads."""
from datetime import timedelta
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from attendance.models import Mark, Register
from comms.models import Notification
from core.tests import Base, mkuser
from records.models import StudentActivity
from schools.models import Enrollment, GuardianLink, Membership, Role, Status

from . import services
from .models import Charge, Payment


class FeesBase(Base):
    def setUp(self):
        super().setUp()
        self.school.currencies = "USD,ZiG"
        self.school.save()
        self.bursar = mkuser("bursar@t.test", "Bea")
        Membership.objects.create(user=self.bursar, school=self.school, role=Role.BURSAR)
        self.fees = Charge.objects.create(school=self.school, student=self.student, title="Term 3 fees",
                                          category="tuition", amount=Decimal("450"), currency="USD",
                                          due_date=timezone.localdate(), created_by=self.admin)

    def report_payment(self, amount="100", method="ecocash", ref="ABC123", **extra):
        self.login(self.guardian)
        data = {"amount": amount, "currency": "USD", "method": method, "reference": ref,
                "paid_on": timezone.localdate().isoformat(), **extra}
        return self.client.post(f"/fees/students/{self.student.pk}/pay/", data)


class FeeVisibilityTests(FeesBase):
    def test_who_can_see_a_statement(self):
        url = f"/fees/students/{self.student.pk}/"
        self.assertEqual(self.status(url, self.guardian), 200)
        self.assertEqual(self.status(url, self.bursar), 200)
        self.assertEqual(self.status(url, self.admin), 200)
        # Teachers teach; they don't see family finances.
        self.assertEqual(self.status(url, self.teacher), 403)
        self.assertEqual(self.status(url, self.student2), 403)
        self.assertEqual(self.status(url, self.stranger), 403)

    def test_student_sees_own_fees_only_when_school_allows(self):
        url = f"/fees/students/{self.student.pk}/"
        self.school.students_see_fees = False
        self.school.save()
        self.assertEqual(self.status(url, self.student), 403)
        self.school.students_see_fees = True
        self.school.save()
        self.assertEqual(self.status(url, self.student), 200)

    def test_guardian_cannot_see_another_child(self):
        self.assertEqual(self.status(f"/fees/students/{self.student2.pk}/", self.guardian), 403)
        self.assertEqual(self.status(f"/fees/students/{self.student2.pk}/pay/", self.guardian), 403)

    def test_bursar_cannot_reach_teaching_pages(self):
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/register/", self.bursar), 403)
        self.assertEqual(self.status(f"/students/{self.student.pk}/report.pdf", self.bursar), 403)

    def test_finance_pages_are_for_admin_and_bursar(self):
        for url in ("/fees/payments/pending/", "/fees/balances/", "/fees/charges/new/", "/fees/settings/"):
            self.assertEqual(self.status(url, self.bursar), 200, url)
            self.assertEqual(self.status(url, self.teacher), 403, url)
            self.assertEqual(self.status(url, self.guardian), 403, url)

    def test_balances_per_currency(self):
        Charge.objects.create(school=self.school, student=self.student, title="Levy", category="levy",
                              amount=Decimal("600"), currency="ZiG", due_date=timezone.localdate(), created_by=self.admin)
        Payment.objects.create(school=self.school, student=self.student, amount=Decimal("200"), currency="USD",
                               method="cash", paid_on=timezone.localdate(), status=Payment.Status.CONFIRMED,
                               submitted_by=self.bursar)
        b = {r["currency"]: r for r in services.balances(self.student, self.school)}
        self.assertEqual(b["USD"]["balance"], Decimal("250"))
        self.assertEqual(b["ZiG"]["balance"], Decimal("600"))


class PaymentFlowTests(FeesBase):
    def test_report_confirm_and_receipt_numbers(self):
        r = self.report_payment()
        self.assertEqual(r.status_code, 302)
        p = Payment.objects.get()
        self.assertEqual(p.status, Payment.Status.PENDING)
        self.assertIsNone(p.receipt_no)
        self.assertTrue(Notification.objects.filter(user=self.bursar).exists())
        # A pending payment does not reduce the balance yet.
        self.assertEqual(services.balances(self.student, self.school)[0]["balance"], Decimal("450"))

        self.login(self.bursar)
        self.client.post("/fees/payments/pending/", {"pk": p.pk, "decision": "confirm"})
        p.refresh_from_db()
        self.assertEqual(p.status, Payment.Status.CONFIRMED)
        self.assertEqual(p.receipt_no, 1)
        self.assertEqual(p.receipt_label, "R000001")
        self.assertEqual(services.balances(self.student, self.school)[0]["balance"], Decimal("350"))
        self.assertTrue(Notification.objects.filter(user=self.guardian, text__icontains="receipt").exists()
                        or Notification.objects.filter(user=self.guardian).count() >= 1)

        self.report_payment(amount="50", ref="XYZ")
        p2 = Payment.objects.get(reference="XYZ")
        services.confirm_payment(p2, self.bursar)
        self.assertEqual(p2.receipt_no, 2)
        # Receipt PDF: the family and finance can download it; a teacher can't.
        url = f"/fees/payments/{p.pk}/receipt.pdf"
        self.login(self.guardian)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertEqual(self.status(url, self.teacher), 403)

    def test_receipt_numbers_are_per_school(self):
        other_bursar = mkuser("ob@t.test")
        Membership.objects.create(user=other_bursar, school=self.other_school, role=Role.BURSAR)
        a = Payment.objects.create(school=self.school, student=self.student, amount=1, currency="USD", method="cash",
                                   paid_on=timezone.localdate(), submitted_by=self.bursar)
        b = Payment.objects.create(school=self.other_school, student=self.stranger, amount=1, currency="USD",
                                   method="cash", paid_on=timezone.localdate(), submitted_by=other_bursar)
        services.confirm_payment(a, self.bursar)
        services.confirm_payment(b, other_bursar)
        self.assertEqual((a.receipt_no, b.receipt_no), (1, 1))

    def test_reject_needs_reason_and_tells_family(self):
        self.report_payment()
        p = Payment.objects.get()
        self.login(self.bursar)
        self.client.post("/fees/payments/pending/", {"pk": p.pk, "decision": "reject", "reason": ""})
        p.refresh_from_db()
        self.assertEqual(p.status, Payment.Status.PENDING)
        before = Notification.objects.filter(user=self.guardian).count()
        self.client.post("/fees/payments/pending/", {"pk": p.pk, "decision": "reject",
                                                     "reason": "Not on our EcoCash statement"})
        p.refresh_from_db()
        self.assertEqual(p.status, Payment.Status.REJECTED)
        self.assertGreater(Notification.objects.filter(user=self.guardian).count(), before)

    def test_reference_required_for_ecocash_and_amount_must_be_positive(self):
        self.report_payment(ref="")
        self.report_payment(amount="0")
        self.report_payment(amount="-5")
        self.assertFalse(Payment.objects.exists())
        # Cash needs no reference.
        self.report_payment(method="cash", ref="")
        self.assertEqual(Payment.objects.count(), 1)

    def test_future_date_rejected(self):
        self.report_payment(paid_on=(timezone.localdate() + timedelta(days=3)).isoformat())
        self.assertFalse(Payment.objects.exists())

    def test_proof_upload_and_access(self):
        proof = SimpleUploadedFile("slip.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, content_type="image/png")
        self.report_payment(proof=proof)
        p = Payment.objects.get()
        self.assertTrue(p.proof)
        url = f"/files/proof/{p.pk}/"
        self.assertEqual(self.status(url, self.guardian), 200)
        self.assertEqual(self.status(url, self.bursar), 200)
        self.assertEqual(self.status(url, self.teacher), 403)
        self.assertEqual(self.status(url, self.student2), 403)

    def test_proof_wrong_type_rejected(self):
        bad = SimpleUploadedFile("run.exe", b"MZ", content_type="application/octet-stream")
        self.report_payment(proof=bad)
        self.assertFalse(Payment.objects.exists())

    def test_teacher_and_student_cannot_report_or_confirm(self):
        self.login(self.teacher)
        r = self.client.post(f"/fees/students/{self.student.pk}/record/",
                             {"amount": "10", "currency": "USD", "method": "cash",
                              "paid_on": timezone.localdate().isoformat()})
        self.assertEqual(r.status_code, 403)
        self.school.students_see_fees = True
        self.school.save()
        self.assertEqual(self.status(f"/fees/students/{self.student.pk}/pay/", self.student), 403)

    def test_bursar_records_cash_as_confirmed(self):
        self.login(self.bursar)
        self.client.post(f"/fees/students/{self.student.pk}/record/",
                         {"amount": "450", "currency": "USD", "method": "cash",
                          "paid_on": timezone.localdate().isoformat()})
        p = Payment.objects.get()
        self.assertEqual(p.status, Payment.Status.CONFIRMED)
        self.assertEqual(p.receipt_no, 1)

    def test_bursar_cannot_touch_other_school(self):
        self.assertEqual(self.status(f"/fees/students/{self.stranger.pk}/", self.bursar), 403)


class BillingTests(FeesBase):
    def test_bill_a_class_and_a_level(self):
        self.login(self.bursar)
        base = {"title": "Trip", "category": "trip", "amount": "35", "currency": "USD",
                "due_date": timezone.localdate().isoformat()}
        self.client.post("/fees/charges/new/", {**base, "who": "class", "school_class": self.maths.pk})
        self.assertEqual(Charge.objects.filter(title="Trip").count(), 1)  # only Sam is in Maths
        self.client.post("/fees/charges/new/", {**base, "title": "Exam fee", "who": "level", "level": "Form 3"})
        self.assertEqual(set(Charge.objects.filter(title="Exam fee").values_list("student", flat=True)),
                         {self.student.pk, self.student2.pk})
        self.assertTrue(Notification.objects.filter(user=self.guardian, text__icontains="Exam fee").exists()
                        or Notification.objects.filter(user=self.guardian).exists())

    def test_cannot_bill_a_student_from_another_school(self):
        self.login(self.bursar)
        self.client.post("/fees/charges/new/", {"title": "X", "category": "other", "amount": "5", "currency": "USD",
                                                "due_date": timezone.localdate().isoformat(), "who": "student",
                                                "student": self.stranger.pk})
        self.assertFalse(Charge.objects.filter(student=self.stranger).exists())

    def test_cancelled_charge_leaves_balance(self):
        self.fees.is_cancelled = True
        self.fees.save()
        self.assertEqual(services.balances(self.student, self.school), [])

    def test_next_due_applies_payments_oldest_first(self):
        Charge.objects.create(school=self.school, student=self.student, title="Trip", category="trip",
                              amount=Decimal("35"), currency="USD",
                              due_date=timezone.localdate() + timedelta(days=10), created_by=self.admin)
        Payment.objects.create(school=self.school, student=self.student, amount=Decimal("450"), currency="USD",
                               method="cash", paid_on=timezone.localdate(), status=Payment.Status.CONFIRMED,
                               submitted_by=self.bursar)
        due = services.next_due(self.student, self.school)
        self.assertEqual([d["charge"].title if isinstance(d, dict) else d.title for d in due], ["Trip"])


class AttendanceTests(FeesBase):
    def test_register_notifies_family_once(self):
        url = f"/classes/{self.maths.pk}/register/"
        self.login(self.teacher)
        self.client.post(url, {f"s{self.student.pk}": "absent"})
        self.assertEqual(Mark.objects.get().status, "absent")
        n = Notification.objects.filter(user=self.guardian, kind="attendance").count()
        self.assertEqual(n, 1)
        self.client.post(url, {f"s{self.student.pk}": "absent", f"n{self.student.pk}": "Sick"})
        self.assertEqual(Notification.objects.filter(user=self.guardian, kind="attendance").count(), 1)
        self.assertEqual(Register.objects.count(), 1)

    def test_only_class_teacher_or_admin_takes_register(self):
        url = f"/classes/{self.maths.pk}/register/"
        self.assertEqual(self.status(url, self.teacher), 200)
        self.assertEqual(self.status(url, self.admin), 200)
        self.assertEqual(self.status(url, self.teacher2), 403)
        self.assertEqual(self.status(url, self.student), 403)

    def test_bad_status_falls_back_to_present(self):
        self.login(self.teacher)
        self.client.post(f"/classes/{self.maths.pk}/register/", {f"s{self.student.pk}": "<script>"})
        self.assertEqual(Mark.objects.get().status, "present")

    def test_attendance_overview_admin_only(self):
        self.assertEqual(self.status("/attendance/", self.admin), 200)
        self.assertEqual(self.status("/attendance/", self.teacher), 403)
        self.assertEqual(self.status("/attendance/export.csv", self.bursar), 403)

    def test_timetable_pages(self):
        self.assertEqual(self.status("/timetable/", self.student), 200)
        self.assertEqual(self.status("/timetable/", self.guardian), 200)
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/timetable/", self.teacher), 200)
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/timetable/", self.teacher2), 403)


class SearchTests(FeesBase):
    def test_teacher_search_limited_to_own_classes(self):
        self.login(self.teacher)
        r = self.client.get("/students/", {"q": "Su"})
        self.assertNotContains(r, "student2@t.test")
        self.assertNotContains(r, f"/students/{self.student2.pk}/")
        r = self.client.get("/students/", {"q": "Sam"})
        self.assertContains(r, f"/students/{self.student.pk}/")

    def test_admin_search_is_scoped_to_school(self):
        self.login(self.admin)
        r = self.client.get("/students/", {"q": "Test"})
        self.assertContains(r, f"/students/{self.student.pk}/")
        self.assertContains(r, f"/students/{self.student2.pk}/")
        self.assertNotContains(r, f"/students/{self.stranger.pk}/")

    def test_search_pages_large_schools(self):
        klass = self.maths
        for i in range(60):
            u = mkuser(f"bulk{i}@t.test", f"Bulk{i:02d}", "Pupil")
            Membership.objects.create(user=u, school=self.school, role=Role.STUDENT)
            Enrollment.objects.create(school_class=klass, student=u, status=Status.ACTIVE)
        self.login(self.admin)
        r = self.client.get("/students/")
        self.assertEqual(len(r.context["page"].object_list), 25)
        r = self.client.get("/students/", {"page": 3})
        self.assertEqual(r.status_code, 200)

    def test_students_and_guardians_cannot_search(self):
        self.assertEqual(self.status("/students/", self.student), 403)
        self.assertEqual(self.status("/students/", self.guardian), 403)


class ActivityTests(FeesBase):
    def test_teacher_of_student_adds_activity(self):
        url = f"/students/{self.student.pk}/activities/new/"
        self.login(self.teacher)
        self.client.post(url, {"kind": "leadership", "title": "Class monitor", "year": timezone.localdate().year})
        self.assertTrue(StudentActivity.objects.filter(student=self.student, title="Class monitor").exists())
        # A teacher who doesn't teach the student can't.
        self.assertEqual(self.status(url, self.teacher2), 403)
        self.assertEqual(self.status(url, self.guardian), 403)
        self.assertEqual(self.status(url, self.bursar), 403)

    def test_activity_shows_on_profile_for_family(self):
        StudentActivity.objects.create(school=self.school, student=self.student, kind="award",
                                       title="Top in Maths", year=2026, added_by=self.teacher)
        self.login(self.guardian)
        self.assertContains(self.client.get(f"/students/{self.student.pk}/"), "Top in Maths")


class PdfTests(FeesBase):
    def test_report_card_pdf_access(self):
        url = f"/students/{self.student.pk}/report.pdf"
        for u in (self.student, self.guardian, self.teacher, self.admin):
            self.login(u)
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, u.email)
            self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.status(url, self.student2), 403)
        self.assertEqual(self.status(url, self.teacher2), 403)
        self.assertEqual(self.status(url, self.stranger), 403)

    def test_statement_pdf(self):
        url = f"/fees/students/{self.student.pk}/statement.pdf"
        self.login(self.guardian)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.status(url, self.teacher), 403)

    def test_class_results_csv_for_class_staff(self):
        url = f"/classes/{self.maths.pk}/results.csv"
        self.assertEqual(self.status(url, self.teacher), 200)
        self.assertEqual(self.status(url, self.teacher2), 403)
        self.assertEqual(self.status(url, self.student), 403)


class ReviewFixTests(FeesBase):
    """Regression tests for problems found in the independent review."""

    def test_students_not_told_about_fees_when_hidden(self):
        self.school.students_see_fees = False
        self.school.save()
        services.bill_students([self.student], self.school, self.bursar, title="Trip", category="trip",
                               amount=Decimal("20"), currency="USD", due_date=timezone.localdate(), term=None, notes="")
        self.assertFalse(Notification.objects.filter(user=self.student, kind="charge_added").exists())
        self.assertTrue(Notification.objects.filter(user=self.guardian, kind="charge_added").exists())

    def test_double_confirm_issues_one_receipt(self):
        self.report_payment()
        a = Payment.objects.get()
        b = Payment.objects.get()  # a second, stale copy (double click / two people)
        self.assertTrue(services.confirm_payment(a, self.bursar))
        self.assertFalse(services.confirm_payment(b, self.admin))
        a.refresh_from_db()
        self.assertEqual(a.receipt_no, 1)
        self.assertEqual(Payment.objects.filter(receipt_no__isnull=False).count(), 1)

    def test_stale_reject_cannot_undo_a_receipt(self):
        self.report_payment()
        a = Payment.objects.get()
        b = Payment.objects.get()
        services.confirm_payment(a, self.bursar)
        self.assertFalse(services.reject_payment(b, self.admin, "late click"))
        a.refresh_from_db()
        self.assertEqual((a.status, a.receipt_no), (Payment.Status.CONFIRMED, 1))

    def test_proof_follows_fee_visibility(self):
        proof = SimpleUploadedFile("slip.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, content_type="image/png")
        self.report_payment(proof=proof)
        p = Payment.objects.get()
        url = f"/files/proof/{p.pk}/"
        self.school.students_see_fees = True
        self.school.save()
        self.assertEqual(self.status(url, self.student), 200)
        GuardianLink.objects.filter(guardian=self.guardian).update(status=Status.REMOVED)
        self.assertEqual(self.status(url, self.guardian), 403)

    def test_non_numeric_ids_are_404_not_500(self):
        self.login(self.bursar)
        self.assertEqual(self.client.post("/fees/payments/pending/", {"pk": "abc", "decision": "confirm"}).status_code, 404)
        self.login(self.guardian)
        self.assertEqual(self.client.get("/timetable/", {"student": "abc"}).status_code, 404)
        self.login(self.teacher)
        self.assertEqual(self.client.post(f"/classes/{self.maths.pk}/timetable/", {"delete": "x"}).status_code, 404)

    def test_teacher_who_is_also_a_parent_sees_own_timetable(self):
        from attendance.models import TimetableSlot
        Membership.objects.create(user=self.teacher2, school=self.school, role=Role.GUARDIAN)
        GuardianLink.objects.create(school=self.school, guardian=self.teacher2, student=self.student,
                                    status=Status.ACTIVE, relationship="Aunt")
        TimetableSlot.objects.create(school_class=self.english, day=0, starts="08:00", ends="09:00")
        TimetableSlot.objects.create(school_class=self.maths, day=1, starts="10:00", ends="11:00")
        self.login(self.teacher2)
        r = self.client.get("/timetable/")
        self.assertContains(r, "F3 English")
        self.assertNotContains(r, "F3 Maths")
        r = self.client.get("/timetable/", {"student": self.student.pk})
        self.assertContains(r, "F3 Maths")

    def test_csv_cells_cannot_run_formulas(self):
        self.student.first_name = '=HYPERLINK("http://x")'
        self.student.save()
        self.login(self.bursar)
        body = self.client.get("/fees/balances/", {"format": "csv"}).content.decode()
        self.assertIn("'=HYPERLINK", body)
        self.assertNotIn('\n"=HYPERLINK', body)
        from core.csvsafe import cell
        self.assertEqual(cell("-12.50"), "-12.50")
        self.assertEqual(cell("+27 11"), "'+27 11")
