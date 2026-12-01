"""End-to-end tests of the rules that matter most: who can see what, and that each flow does what it says."""
import csv
import io
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from assessments.analytics import fixit_plan
from assessments.models import Answer, Attempt, Choice, Exam, ExamResult, Question
from comms.models import Announcement, AnnouncementReceipt, Notification, Thread
from learning.models import Homework, LibraryItem, Submission, SubmissionFile
from schools.models import (Enrollment, GuardianLink, Invite, Membership, Role, School, SchoolClass, Status, Topic)

PW = "Tested-Pass-2026"
MEDIA = tempfile.mkdtemp()


def mkuser(email, first="Test", last="User", password=PW):
    return User.objects.create_user(email=email, password=password, first_name=first, last_name=last)


@override_settings(MEDIA_ROOT=MEDIA, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.clear()
        self.school = School.objects.create(name="Test School", offers_cambridge=True)
        self.other_school = School.objects.create(name="Other School")
        self.admin = mkuser("admin@t.test", "Ada")
        self.teacher = mkuser("teacher@t.test", "Tom")
        self.teacher2 = mkuser("teacher2@t.test", "Tia")
        self.student = mkuser("student@t.test", "Sam")
        self.student2 = mkuser("student2@t.test", "Sue")
        self.guardian = mkuser("guardian@t.test", "Gina")
        self.stranger = mkuser("stranger@t.test", "Stan")
        Membership.objects.create(user=self.admin, school=self.school, role=Role.ADMIN)
        for t in (self.teacher, self.teacher2):
            Membership.objects.create(user=t, school=self.school, role=Role.TEACHER)
        for s in (self.student, self.student2):
            Membership.objects.create(user=s, school=self.school, role=Role.STUDENT)
        Membership.objects.create(user=self.guardian, school=self.school, role=Role.GUARDIAN)
        Membership.objects.create(user=self.stranger, school=self.other_school, role=Role.STUDENT)
        self.maths = SchoolClass.objects.create(school=self.school, name="F3 Maths", level="Form 3", subject="Maths")
        self.maths.teachers.add(self.teacher)
        self.english = SchoolClass.objects.create(school=self.school, name="F3 English", level="Form 3",
                                                  subject="English")
        self.english.teachers.add(self.teacher2)
        Enrollment.objects.create(school_class=self.maths, student=self.student, status=Status.ACTIVE)
        Enrollment.objects.create(school_class=self.english, student=self.student2, status=Status.ACTIVE)
        GuardianLink.objects.create(school=self.school, guardian=self.guardian, student=self.student,
                                    status=Status.ACTIVE, relationship="Mother")
        self.topic = Topic.objects.create(school_class=self.maths, name="Quadratics")
        self.topic2 = Topic.objects.create(school_class=self.maths, name="Indices")

    def login(self, user):
        self.client.logout()
        self.assertTrue(self.client.login(email=user.email, password=PW))

    def status(self, url, user, method="get", **data):
        self.login(user)
        return getattr(self.client, method)(url, data).status_code

    def make_paper(self, kind, **kw):
        exam = Exam.objects.create(school_class=self.maths, kind=kind, title=f"{kind} paper", is_published=True, **kw)
        q1 = Question.objects.create(exam=exam, order=1, type=Question.Type.MCQ, prompt="2+2?", marks=2, topic=self.topic)
        right = Choice.objects.create(question=q1, text="4", is_correct=True)
        wrong = Choice.objects.create(question=q1, text="5")
        q2 = Question.objects.create(exam=exam, order=2, type=Question.Type.SHORT, prompt="5^0?", marks=1,
                                     topic=self.topic2, accepted_answers="1\none")
        q3 = Question.objects.create(exam=exam, order=3, type=Question.Type.WRITTEN, prompt="Explain", marks=3,
                                     topic=self.topic)
        return exam, q1, q2, q3, right, wrong

    def sit(self, exam, answers):
        self.login(self.student)
        self.client.post(f"/papers/{exam.pk}/take/")
        self.client.post(f"/papers/{exam.pk}/take/", {"submit_paper": "1", **answers})
        return Attempt.objects.filter(exam=exam, student=self.student).latest("started_at")



class AccessTests(Base):
    def test_class_visible_only_to_connected_people(self):
        url = f"/classes/{self.maths.pk}/"
        for u in (self.teacher, self.admin, self.student, self.guardian):
            self.assertEqual(self.status(url, u), 200, u)
        for u in (self.student2, self.teacher2):
            self.assertEqual(self.status(url, u), 403, u)
        self.assertEqual(self.status(url, self.stranger), 404)  # other school's class doesn't exist for them

    def test_pending_guardian_sees_nothing(self):
        g = mkuser("pending@t.test")
        Membership.objects.create(user=g, school=self.school, role=Role.GUARDIAN, status=Status.PENDING)
        GuardianLink.objects.create(school=self.school, guardian=g, student=self.student, status=Status.PENDING)
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/", g), 302)  # no active school -> Today
        self.assertEqual(self.status(f"/progress/?student={self.student.pk}", g), 302)

    def test_progress_of_other_student_forbidden(self):
        self.assertEqual(self.status(f"/progress/?student={self.student.pk}", self.student2), 403)
        self.assertEqual(self.status(f"/progress/?student={self.student2.pk}", self.guardian), 403)
        self.assertEqual(self.status(f"/progress/?student={self.student.pk}", self.teacher), 200)
        self.assertEqual(self.status(f"/progress/?student={self.student.pk}", self.teacher2), 403)

    def test_files_are_private(self):
        hw = Homework.objects.create(school_class=self.maths, title="HW", due_at=timezone.now() + timedelta(days=1))
        sub = Submission.objects.create(homework=hw, student=self.student, text="x")
        f = SubmissionFile(submission=sub, file=SimpleUploadedFile("page.jpg", b"\xff\xd8\xff fake", "image/jpeg"))
        f.capture_file_meta()
        f.save()
        url = f"/files/submission/{f.pk}/"
        for u in (self.student, self.guardian, self.teacher, self.admin):
            self.assertEqual(self.status(url, u), 200, u)
        for u in (self.student2, self.teacher2):
            self.assertEqual(self.status(url, u), 403, u)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)  # to sign-in

    def test_platform_staff_cannot_read_school_work(self):
        staff = mkuser("ops@t.test")
        staff.is_staff = True
        staff.save()
        self.assertEqual(self.status("/platform/", staff), 200)
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/", staff), 302)
        self.assertEqual(self.status("/platform/", self.admin), 403)

    def test_student_cannot_use_teacher_pages(self):
        for url in ("/marking/", "/approvals/", f"/classes/{self.maths.pk}/people/", "/school/",
                    f"/classes/{self.maths.pk}/homework/new/", "/notices/new/"):
            self.assertEqual(self.status(url, self.student), 403, url)

    def test_teacher_cannot_manage_another_teachers_class(self):
        self.assertEqual(self.status(f"/classes/{self.english.pk}/people/", self.teacher), 403)
        self.assertEqual(self.status(f"/classes/{self.english.pk}/homework/new/", self.teacher), 403)


class JoiningTests(Base):
    def test_student_self_join_then_teacher_approves(self):
        r = self.client.post("/join/student/", {"first_name": "New", "last_name": "Kid", "email": "New@T.test",
                                                "password": PW, "school_code": self.school.code.lower(),
                                                "class_code": self.maths.code})
        self.assertEqual(r.status_code, 302)
        kid = User.objects.get(email="new@t.test")
        enr = Enrollment.objects.get(student=kid)
        self.assertEqual(enr.status, Status.PENDING)
        self.assertTrue(Notification.objects.filter(user=self.teacher, kind="join_request").exists())
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/", kid), 302)
        self.login(self.teacher)
        self.client.post("/approvals/", {"kind": "enrollment", "pk": enr.pk, "decision": "approve"})
        enr.refresh_from_db()
        self.assertEqual(enr.status, Status.ACTIVE)
        self.assertEqual(Membership.objects.get(user=kid, school=self.school, role=Role.STUDENT).status, Status.ACTIVE)
        self.assertEqual(self.status(f"/classes/{self.maths.pk}/", kid), 200)

    def test_wrong_codes_rejected(self):
        r = self.client.post("/join/student/", {"first_name": "A", "last_name": "B", "email": "ab@t.test",
                                                "password": PW, "school_code": "ZZZZZZ", "class_code": self.maths.code})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(email="ab@t.test").exists())

    def test_other_teacher_cannot_approve(self):
        kid = mkuser("kid@t.test")
        enr = Enrollment.objects.create(school_class=self.maths, student=kid, status=Status.PENDING)
        self.login(self.teacher2)
        r = self.client.post("/approvals/", {"kind": "enrollment", "pk": enr.pk, "decision": "approve"})
        self.assertEqual(r.status_code, 403)

    def test_guardian_adds_child_without_account(self):
        g = mkuser("dad@t.test", "Dan")
        self.login(g)
        self.client.post("/family/add/", {"mode": "new", "child_first_name": "Tiny", "child_last_name": "Tot",
                                          "relationship": "Father", "school_code": self.school.code,
                                          "class_code": self.maths.code})
        child = User.objects.get(first_name="Tiny")
        self.assertIsNone(child.email)
        self.assertFalse(child.can_log_in)
        enr = Enrollment.objects.get(student=child)
        self.login(self.teacher)
        self.client.post("/approvals/", {"kind": "enrollment", "pk": enr.pk, "decision": "approve"})
        link = GuardianLink.objects.get(guardian=g, student=child)
        self.assertEqual(link.status, Status.ACTIVE)  # approved together with the child's place
        self.assertEqual(self.status(f"/progress/?student={child.pk}", g), 200)

    def test_guardian_with_family_code(self):
        g = mkuser("aunt@t.test")
        self.login(g)
        self.client.post("/family/add/", {"mode": "code", "family_code": self.student.family_code.lower(),
                                          "school_code": self.school.code, "relationship": "Aunt"})
        link = GuardianLink.objects.get(guardian=g, student=self.student)
        self.assertEqual(link.status, Status.PENDING)
        self.login(self.teacher)  # teaches the child, so may approve
        self.client.post("/approvals/", {"kind": "link", "pk": link.pk, "decision": "approve"})
        link.refresh_from_db()
        self.assertEqual(link.status, Status.ACTIVE)

    def test_invite_new_user_and_existing_user(self):
        self.login(self.teacher)
        self.client.post(f"/classes/{self.maths.pk}/people/", {"action": "invite",
                                                               "emails": "fresh@t.test\nstudent2@t.test"})
        self.assertEqual(len(mail.outbox), 2)
        inv = Invite.objects.get(email="fresh@t.test")
        self.client.logout()
        r = self.client.post(inv.get_absolute_url(), {"first_name": "Fresh", "last_name": "One", "password": PW})
        self.assertEqual(r.status_code, 302)
        fresh = User.objects.get(email="fresh@t.test")
        self.assertTrue(Enrollment.objects.filter(student=fresh, school_class=self.maths, status=Status.ACTIVE).exists())
        # existing account must sign in first
        inv2 = Invite.objects.get(email="student2@t.test")
        self.client.logout()
        r = self.client.get(inv2.get_absolute_url())
        self.assertIn("/sign-in/", r["Location"])
        self.login(self.student2)
        self.client.post(inv2.get_absolute_url())
        self.assertTrue(Enrollment.objects.filter(student=self.student2, school_class=self.maths,
                                                  status=Status.ACTIVE).exists())
        # used invites can't be reused
        self.client.logout()
        self.assertEqual(self.client.get(inv.get_absolute_url()).status_code, 410)

    def test_login_invite_for_child_added_by_guardian(self):
        child = User.objects.create_user(email=None, password=None, first_name="Little", last_name="One")
        Membership.objects.create(user=child, school=self.school, role=Role.STUDENT)
        Enrollment.objects.create(school_class=self.maths, student=child, status=Status.ACTIVE)
        self.login(self.teacher)
        self.client.post(f"/classes/{self.maths.pk}/people/{child.pk}/family/",
                         {"action": "student_login", "email": "little@t.test"})
        inv = Invite.objects.get(email="little@t.test")
        self.client.logout()
        self.client.post(inv.get_absolute_url(), {"first_name": "Little", "last_name": "One", "password": PW})
        child.refresh_from_db()
        self.assertEqual(child.email, "little@t.test")
        self.assertTrue(child.can_log_in)
        self.assertEqual(User.objects.filter(first_name="Little").count(), 1)

    def test_login_lockout_and_safe_redirect(self):
        for _ in range(10):
            self.client.post("/sign-in/", {"email": "student@t.test", "password": "wrong"})
        r = self.client.post("/sign-in/", {"email": "student@t.test", "password": PW})
        self.assertEqual(r.status_code, 200)  # locked out even with the right password
        cache.clear()
        r = self.client.post("/sign-in/?next=https://evil.example/", {"email": "student@t.test", "password": PW,
                                                                     "next": "https://evil.example/"})
        self.assertEqual(r["Location"], "/")


class HomeworkTests(Base):
    def test_full_homework_cycle(self):
        self.login(self.teacher)
        due = (timezone.localtime() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(f"/classes/{self.maths.pk}/homework/new/", {"title": "Ex 1", "due_at": due, "max_mark": 10})
        hw = Homework.objects.get(title="Ex 1")
        self.assertTrue(Notification.objects.filter(user=self.guardian, kind="homework_set").exists())
        self.login(self.student)
        r = self.client.post(hw.get_absolute_url(), {"text": "", "files": [
            SimpleUploadedFile("p1.jpg", b"\xff\xd8\xffdata", "image/jpeg")]})
        self.assertEqual(r.status_code, 302)
        sub = Submission.objects.get(homework=hw, student=self.student)
        self.assertEqual(sub.files.count(), 1)
        self.assertGreater(sub.files.first().size_bytes, 0)
        # empty hand-in refused
        self.login(self.student)
        Submission.objects.filter(pk=sub.pk).update(state=Submission.State.SUBMITTED)
        r = self.client.post(hw.get_absolute_url(), {"text": ""})
        self.assertContains(r, "Add an answer")
        self.login(self.teacher)
        self.client.post(f"/submissions/{sub.pk}/", {"mark": "8", "teacher_comment": "Good"})
        sub.refresh_from_db()
        self.assertEqual(sub.state, Submission.State.RETURNED)
        self.assertEqual(sub.mark, Decimal("8"))
        self.assertTrue(Notification.objects.filter(user=self.guardian, kind="homework_marked").exists())
        self.assertTrue(Notification.objects.filter(user=self.student, kind="homework_marked").exists())
        # mark above maximum is refused
        r = self.client.post(f"/submissions/{sub.pk}/", {"mark": "11", "teacher_comment": ""})
        self.assertEqual(r.status_code, 200)

    def test_blocked_file_type(self):
        hw = Homework.objects.create(school_class=self.maths, title="HW", due_at=timezone.now() + timedelta(days=1))
        self.login(self.student)
        r = self.client.post(hw.get_absolute_url(), {"text": "x", "files": [
            SimpleUploadedFile("evil.exe", b"MZ", "application/octet-stream")]})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Submission.objects.filter(homework=hw).exists())

    def test_library_upload_and_access(self):
        self.login(self.teacher)
        self.client.post(f"/classes/{self.maths.pk}/library/", {
            "title": "Notes", "file": SimpleUploadedFile("notes.pdf", b"%PDF-1.4 x", "application/pdf"),
            "topics": [self.topic.pk]})
        item = LibraryItem.objects.get(title="Notes")
        self.assertEqual(self.status(f"/files/library/{item.pk}/", self.student), 200)
        self.assertEqual(self.status(f"/files/library/{item.pk}/", self.student2), 403)


class ExamTests(Base):
    def test_practice_auto_marking(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.PRACTICE)
        att = self.sit(exam, {f"q{q1.pk}": right.pk, f"q{q2.pk}": "  ONE ", f"q{q3.pk}": "Because"})
        self.assertEqual(att.score, Decimal("3"))
        self.assertEqual(att.max_score, 6)
        self.assertTrue(att.needs_marking)
        self.assertEqual(self.status(f"/attempts/{att.pk}/", self.student), 200)
        self.assertEqual(self.status(f"/attempts/{att.pk}/", self.guardian), 200)
        self.assertEqual(self.status(f"/attempts/{att.pk}/", self.student2), 403)
        # teacher marks the written answer
        a3 = Answer.objects.get(attempt=att, question=q3)
        self.login(self.teacher)
        self.client.post(f"/attempts/{att.pk}/mark/", {f"a{a3.pk}": "2", f"f{a3.pk}": "Nearly"})
        att.refresh_from_db()
        self.assertEqual(att.score, Decimal("5"))
        self.assertFalse(att.needs_marking)
        # practice can be repeated
        att2 = self.sit(exam, {f"q{q1.pk}": wrong.pk})
        self.assertNotEqual(att.pk, att2.pk)
        self.assertEqual(att2.score, Decimal("0"))

    def test_class_mock_once_hidden_until_release(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.CLASS_MOCK)
        q3.delete()
        att = self.sit(exam, {f"q{q1.pk}": right.pk, f"q{q2.pk}": "1"})
        self.assertEqual(att.score, Decimal("3"))
        res = ExamResult.objects.get(exam=exam, student=self.student)
        self.assertEqual(res.mark, Decimal("3"))
        # second sitting refused
        self.client.post(f"/papers/{exam.pk}/take/")
        self.assertEqual(Attempt.objects.filter(exam=exam, student=self.student).count(), 1)
        # result and answers hidden before release
        self.assertEqual(self.status(f"/attempts/{att.pk}/", self.student), 403)
        r = self.client.get(f"/progress/?class={self.maths.pk}")
        self.assertNotContains(r, "100%")
        # teacher adds areas of improvement and releases
        self.login(self.teacher)
        self.client.post(f"/papers/{exam.pk}/results/", {f"mark_{self.student.pk}": "3",
                                                         f"comment_{self.student.pk}": "Practise indices",
                                                         f"topics_{self.student.pk}": [self.topic2.pk]})
        self.client.post(f"/papers/{exam.pk}/release/")
        exam.refresh_from_db()
        self.assertTrue(exam.results_released)
        self.assertTrue(Notification.objects.filter(user=self.guardian, kind="results_released").exists())
        self.login(self.guardian)
        r = self.client.get(f"/progress/?student={self.student.pk}")
        self.assertContains(r, "Practise indices")
        self.assertContains(r, "100%")
        plan = fixit_plan(self.student, self.maths)
        self.assertEqual([i["topic"].name for i in plan], ["Indices"])
        self.assertFalse(plan[0]["mastered"])

    def test_fixit_topic_mastered_after_practice(self):
        mock, *_ = self.make_paper(Exam.Kind.CLASS_MOCK)
        res = ExamResult.objects.create(exam=mock, student=self.student, mark=1, out_of=6)
        res.improvement_topics.set([self.topic])
        mock.results_released, mock.released_at = True, timezone.now() - timedelta(days=2)
        mock.save()
        practice, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.PRACTICE)
        for _ in range(2):
            self.sit(practice, {f"q{q1.pk}": right.pk})
        plan = fixit_plan(self.student, self.maths)
        quad = next(i for i in plan if i["topic"] == self.topic)
        self.assertTrue(quad["mastered"])

    def test_release_blocked_while_written_answers_unmarked(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.CLASS_MOCK)
        self.sit(exam, {f"q{q1.pk}": right.pk, f"q{q3.pk}": "essay"})
        self.login(self.teacher)
        self.client.post(f"/papers/{exam.pk}/release/")
        exam.refresh_from_db()
        self.assertFalse(exam.results_released)

    def test_term_exam_marks_validation(self):
        exam = Exam.objects.create(school_class=self.maths, kind=Exam.Kind.TERM, title="Term", out_of=100,
                                   is_published=True)
        self.login(self.teacher)
        r = self.client.post(f"/papers/{exam.pk}/results/", {f"mark_{self.student.pk}": "150"})
        self.assertContains(r, "between 0 and 100")
        self.assertFalse(ExamResult.objects.filter(exam=exam, mark__isnull=False).exists())
        self.client.post(f"/papers/{exam.pk}/results/", {f"mark_{self.student.pk}": "72"})
        self.assertEqual(ExamResult.objects.get(exam=exam, student=self.student).percent, 72)


class CommsTests(Base):
    def test_announcement_receipts_and_ack(self):
        self.login(self.teacher)
        self.client.post("/notices/new/", {"school_class": self.maths.pk, "audience": "guardians",
                                           "title": "Trip", "body": "Please sign", "requires_ack": "on"})
        a = Announcement.objects.get(title="Trip")
        self.assertEqual(set(a.receipts.values_list("user__email", flat=True)), {"guardian@t.test"})
        self.assertEqual(self.status(a.get_absolute_url(), self.student), 403)  # guardians only
        self.login(self.guardian)
        self.client.get(a.get_absolute_url())
        rec = AnnouncementReceipt.objects.get(announcement=a, user=self.guardian)
        self.assertIsNotNone(rec.seen_at)
        self.assertIsNone(rec.acknowledged_at)
        self.client.post(a.get_absolute_url(), {"ack": "1"})
        rec.refresh_from_db()
        self.assertIsNotNone(rec.acknowledged_at)
        self.login(self.teacher)
        self.assertContains(self.client.get(a.get_absolute_url()), "1 acknowledged")

    def test_teacher_cannot_send_to_other_class_or_whole_school(self):
        self.login(self.teacher)
        r = self.client.post("/notices/new/", {"school_class": self.english.pk, "audience": "guardians",
                                               "title": "X", "body": "Y"})
        self.assertEqual(r.status_code, 200)  # not a valid choice for this teacher
        self.assertFalse(Announcement.objects.filter(title="X").exists())

    def test_guardian_messages_teacher(self):
        self.login(self.guardian)
        self.client.post("/messages/new/", {"student": self.student.pk, "teacher": self.teacher.pk,
                                            "subject": "Absence", "body": "Sam is ill today"})
        t = Thread.objects.get(subject="Absence")
        self.assertEqual(set(t.participants.all()), {self.guardian, self.teacher})
        self.assertEqual(self.status(t.get_absolute_url(), self.teacher2), 403)
        self.login(self.teacher)
        self.client.get(t.get_absolute_url())
        self.assertTrue(t.messages.first().seen_by.filter(user=self.teacher).exists())

    def test_guardian_cannot_message_about_other_child(self):
        self.login(self.guardian)
        r = self.client.post("/messages/new/", {"student": self.student2.pk, "teacher": self.teacher2.pk,
                                                "subject": "Hi", "body": "x"})
        self.assertEqual(r.status_code, 403)


class PlatformTests(Base):
    def test_usage_csv(self):
        staff = mkuser("ops@t.test")
        staff.is_staff = True
        staff.save()
        self.login(staff)
        r = self.client.get("/platform/usage.csv")
        rows = list(csv.reader(io.StringIO(r.content.decode())))
        self.assertEqual(rows[0][1], "School")
        test_row = next(row for row in rows if row[1] == "Test School")
        self.assertEqual(test_row[5], "2")  # students
        self.assertEqual(test_row[7], "2")  # teachers

    def test_create_school_invites_admin(self):
        staff = mkuser("ops@t.test")
        staff.is_staff = True
        staff.save()
        self.login(staff)
        self.client.post("/platform/schools/new/", {"name": "New Academy", "country": "ZW", "offers_zimsec": "on",
                                                    "hosting": "cloud_aws", "admin_email": "head@new.test"})
        s = School.objects.get(name="New Academy")
        self.assertEqual(s.hosting, "cloud_aws")
        self.assertTrue(Invite.objects.filter(school=s, email="head@new.test", role=Role.ADMIN).exists())
        self.assertEqual(len(mail.outbox), 1)


class PageSmokeTests(Base):
    def test_public_pages(self):
        for url in ("/sign-in/", "/join/", "/join/student/", "/join/guardian/", "/password/reset/",
                    "/manifest.webmanifest", "/sw.js", "/offline/", "/healthz"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_security_headers(self):
        r = self.client.get("/sign-in/")
        self.assertIn("frame-ancestors 'none'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")


class ReviewFixTests(Base):
    """Regression tests for the issues found in the independent review."""

    def test_child_login_invite_cannot_be_reused_to_take_over(self):
        child = User.objects.create_user(email=None, password=None, first_name="Kid", last_name="K")
        Membership.objects.create(user=child, school=self.school, role=Role.STUDENT)
        Enrollment.objects.create(school_class=self.maths, student=child, status=Status.ACTIVE)
        self.login(self.teacher)
        for email in ("typo@t.test", "kid@t.test"):
            self.client.post(f"/classes/{self.maths.pk}/people/{child.pk}/family/",
                             {"action": "student_login", "email": email})
        typo, real = Invite.objects.get(email="typo@t.test"), Invite.objects.get(email="kid@t.test")
        self.client.logout()
        self.client.post(real.get_absolute_url(), {"first_name": "Kid", "last_name": "K", "password": PW})
        self.client.logout()
        r = self.client.post(typo.get_absolute_url(), {"first_name": "Evil", "last_name": "X", "password": PW})
        self.assertIn(r.status_code, (404, 410))
        child.refresh_from_db()
        self.assertEqual(child.email, "kid@t.test")
        self.assertTrue(child.check_password(PW))

    def test_removed_guardian_loses_thread_access(self):
        t = Thread.objects.create(school=self.school, student=self.student, subject="S", created_by=self.teacher)
        t.participants.set([self.teacher, self.guardian])
        link = GuardianLink.objects.get(guardian=self.guardian, student=self.student)
        self.assertEqual(self.status(t.get_absolute_url(), self.guardian), 200)
        self.login(self.admin)
        self.client.post(f"/family-links/{link.pk}/remove/")
        self.assertEqual(self.status(t.get_absolute_url(), self.guardian), 403)
        link.status = Status.ACTIVE  # even if re-linked later, a stale participant row alone isn't enough
        link.save()
        t.participants.add(self.guardian)
        GuardianLink.objects.filter(pk=link.pk).update(status=Status.REMOVED)
        self.assertEqual(self.status(t.get_absolute_url(), self.guardian), 403)

    def test_today_only_shows_current_school(self):
        other_class = SchoolClass.objects.create(school=self.other_school, name="Other", level="F3", subject="Art")
        Membership.objects.create(user=self.student, school=self.other_school, role=Role.STUDENT)
        Enrollment.objects.create(school_class=other_class, student=self.student, status=Status.ACTIVE)
        ex = Exam.objects.create(school_class=other_class, kind=Exam.Kind.TERM, title="Secret Art exam", out_of=10,
                                 is_published=True, results_released=True, released_at=timezone.now())
        ExamResult.objects.create(exam=ex, student=self.student, mark=9, out_of=10)
        self.login(self.guardian)
        self.assertNotContains(self.client.get("/"), "Secret Art exam")

    def test_other_teacher_of_child_cannot_download_homework(self):
        Enrollment.objects.create(school_class=self.english, student=self.student, status=Status.ACTIVE)
        hw = Homework.objects.create(school_class=self.maths, title="HW", due_at=timezone.now() + timedelta(days=1))
        sub = Submission.objects.create(homework=hw, student=self.student, text="x")
        f = SubmissionFile(submission=sub, file=SimpleUploadedFile("p.jpg", b"\xff\xd8\xff", "image/jpeg"))
        f.capture_file_meta()
        f.save()
        self.assertEqual(self.status(f"/files/submission/{f.pk}/", self.teacher2), 403)

    def test_teacher_cannot_approve_guardian_of_pending_child(self):
        kid = mkuser("pend@t.test")
        Enrollment.objects.create(school_class=self.maths, student=kid, status=Status.PENDING)
        stranger_link = GuardianLink.objects.create(school=self.school, guardian=self.stranger, student=kid,
                                                    status=Status.PENDING)
        self.login(self.teacher)
        r = self.client.post("/approvals/", {"kind": "link", "pk": stranger_link.pk, "decision": "approve"})
        self.assertEqual(r.status_code, 403)

    def test_admin_cannot_view_other_schools_child(self):
        self.assertEqual(self.status(f"/students/{self.stranger.pk}/", self.admin), 403)

    def test_editing_question_keeps_answers(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.PRACTICE)
        att = self.sit(exam, {f"q{q1.pk}": right.pk})
        self.login(self.teacher)
        self.client.post(f"/papers/{exam.pk}/questions/{q1.pk}/", {
            "type": "mcq", "prompt": "2 + 2 = ?", "marks": 2, "choice_1": "4", "choice_2": "5", "correct": "1"})
        self.assertEqual(Answer.objects.get(attempt=att, question=q1).choice_id, right.pk)
        mock, m1, *_ = self.make_paper(Exam.Kind.CLASS_MOCK)
        self.sit(mock, {})
        self.login(self.teacher)
        self.client.post(f"/papers/{mock.pk}/questions/{m1.pk}/", {
            "type": "mcq", "prompt": "changed", "marks": 2, "choice_1": "a", "choice_2": "b", "correct": "1"})
        m1.refresh_from_db()
        self.assertEqual(m1.prompt, "2+2?")

    def test_release_closes_mock_and_waits_for_sitters(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.CLASS_MOCK)
        q3.delete()
        self.login(self.student)
        self.client.post(f"/papers/{exam.pk}/take/")  # started, not handed in
        self.login(self.teacher)
        self.client.post(f"/papers/{exam.pk}/release/")
        exam.refresh_from_db()
        self.assertFalse(exam.results_released)
        Attempt.objects.filter(exam=exam).update(submitted_at=timezone.now())
        self.client.post(f"/papers/{exam.pk}/release/")
        exam.refresh_from_db()
        self.assertTrue(exam.results_released)
        self.assertLessEqual(exam.closes_at, timezone.now())
        self.assertFalse(exam.is_open())

    def test_late_hand_in_is_flagged(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.CLASS_MOCK, time_limit_minutes=10)
        self.login(self.student)
        self.client.post(f"/papers/{exam.pk}/take/")
        Attempt.objects.filter(exam=exam).update(started_at=timezone.now() - timedelta(minutes=30))
        self.client.post(f"/papers/{exam.pk}/take/", {"submit_paper": "1", f"q{q1.pk}": right.pk})
        self.assertTrue(Attempt.objects.get(exam=exam).is_late)

    def test_nan_mark_is_rejected_without_error(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.PRACTICE)
        att = self.sit(exam, {f"q{q3.pk}": "essay"})
        a3 = Answer.objects.get(attempt=att, question=q3)
        self.login(self.teacher)
        r = self.client.post(f"/attempts/{att.pk}/mark/", {f"a{a3.pk}": "NaN"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "enter a mark from 0 to 3")
        a3.refresh_from_db()
        self.assertIsNone(a3.awarded)

    def test_results_entry_keeps_typed_values_on_error(self):
        exam = Exam.objects.create(school_class=self.maths, kind=Exam.Kind.TERM, title="T", out_of=50,
                                   is_published=True)
        Enrollment.objects.create(school_class=self.maths, student=self.student2, status=Status.ACTIVE)
        self.login(self.teacher)
        r = self.client.post(f"/papers/{exam.pk}/results/", {
            f"mark_{self.student.pk}": "40", f"comment_{self.student.pk}": "Keep this comment",
            f"topics_{self.student.pk}": [self.topic.pk], f"mark_{self.student2.pk}": "999"})
        self.assertContains(r, "Keep this comment")
        self.assertContains(r, f'value="{self.topic.pk}" checked')

    def test_teacher_correction_not_overwritten(self):
        exam, q1, q2, q3, right, wrong = self.make_paper(Exam.Kind.CLASS_MOCK)
        att = self.sit(exam, {f"q{q1.pk}": right.pk, f"q{q3.pk}": "essay"})
        self.login(self.teacher)
        self.client.post(f"/papers/{exam.pk}/results/", {f"mark_{self.student.pk}": "5"})
        a3 = Answer.objects.get(attempt=att, question=q3)
        self.client.post(f"/attempts/{att.pk}/mark/", {f"a{a3.pk}": "1"})
        self.assertEqual(ExamResult.objects.get(exam=exam, student=self.student).mark, Decimal("5"))

    def test_notifications_queue_email_instead_of_sending(self):
        from comms.models import OutgoingEmail
        mail.outbox.clear()
        self.login(self.teacher)
        self.client.post("/notices/new/", {"school_class": self.maths.pk, "audience": "everyone",
                                           "title": "Queued", "body": "x"})
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(OutgoingEmail.objects.filter(subject__contains="Queued").count(), 2)
        from django.core.management import call_command
        call_command("send_queued_emails", stdout=io.StringIO())
        self.assertEqual(len(mail.outbox), 2)
        self.assertFalse(OutgoingEmail.objects.filter(sent_at__isnull=True).exists())
