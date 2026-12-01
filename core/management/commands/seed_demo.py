"""Creates a SAMPLE school for demonstrations and screenshots. Everyone in it is made up, every email uses the
reserved example.com domain, and the school is flagged is_sample so the app labels it everywhere.
Maths questions are simple, checked examples; nothing claims to be ZIMSEC or Cambridge material.

    python manage.py seed_demo            # create (refuses if the sample school exists)
    python manage.py seed_demo --reset    # delete the sample school and its people, then create again
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from assessments.models import Answer, Attempt, Choice, Exam, ExamResult, Question
from assessments.views import auto_mark, sync_result
from comms.models import Announcement, AnnouncementReceipt, Message, Thread
from comms.views import recipients_for
from learning.models import Homework, LibraryItem, Submission
from schools.models import (Enrollment, GradeBand, GuardianLink, Membership, Role, School, SchoolClass, Status,
                            Term, Topic)

PASSWORD = "Sample-2026!"
SAMPLE_NAME = "PledgePoint Demo High School (sample)"


def person(email, first, last, password=True, staff=False):
    u = User.objects.create_user(email=email, password=PASSWORD if password else None, first_name=first,
                                 last_name=last)
    if staff:
        u.is_staff = True
        u.save()
    return u


class Command(BaseCommand):
    help = "Create a clearly labelled sample school with made-up people for demos."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true")

    @transaction.atomic
    def handle(self, *args, **opts):
        existing = School.objects.filter(name=SAMPLE_NAME, is_sample=True).first()
        if existing:
            if not opts["reset"]:
                raise CommandError("The sample school already exists. Use --reset to recreate it.")
            ids = set(Membership.objects.filter(school=existing).values_list("user_id", flat=True))
            existing.delete()
            User.objects.filter(pk__in=ids, email__endswith="@example.com").delete()
            User.objects.filter(pk__in=ids, email__isnull=True).delete()
            User.objects.filter(email="platform@example.com").delete()
        rnd = random.Random(2026)
        now = timezone.now()

        platform = person("platform@example.com", "Platform", "Admin", staff=True)
        school = School.objects.create(name=SAMPLE_NAME, town="Harare", country="ZW", offers_zimsec=True,
                                       offers_cambridge=True, is_sample=True, show_class_position=True,
                                       contact_email="office@example.com", currencies="USD,ZiG",
                                       ecocash_details="Merchant code 000000 (sample, not a real merchant)",
                                       bank_details="Sample Bank, account name: PledgePoint Demo High School, "
                                                    "account 0000000000 (sample, not a real account). "
                                                    "Use the student's full name as the reference.",
                                       cash_details="Bursar's office, Monday to Friday, 08:00 to 15:00")
        for label, pct in (("A", 75), ("B", 65), ("C", 50), ("D", 40), ("E", 30)):
            GradeBand.objects.create(school=school, label=label, min_percent=pct)
        term = Term.objects.create(school=school, name="Term 3 2026", starts_on=(now - timedelta(days=40)).date(),
                                   ends_on=(now + timedelta(days=50)).date())

        head = person("head@example.com", "Grace", "Mapfumo")
        teacher = person("teacher@example.com", "Tendai", "Moyo")
        teacher2 = person("english@example.com", "Ruvimbo", "Banda")
        Membership.objects.create(user=head, school=school, role=Role.ADMIN)
        for t in (teacher, teacher2):
            Membership.objects.create(user=t, school=school, role=Role.TEACHER)

        maths = SchoolClass.objects.create(school=school, name="Form 3 Blue Mathematics", level="Form 3",
                                           subject="Mathematics", board="ZIMSEC")
        maths.teachers.add(teacher)
        english = SchoolClass.objects.create(school=school, name="Form 3 Blue English", level="Form 3",
                                             subject="English Language", board="ZIMSEC")
        english.teachers.add(teacher2)
        topics = {n: Topic.objects.create(school_class=maths, name=n, order=i) for i, n in enumerate(
            ["Quadratic equations", "Indices", "Simultaneous equations", "Expansion and factorisation"])}
        e_topics = [Topic.objects.create(school_class=english, name=n, order=i) for i, n in enumerate(
            ["Comprehension", "Summary writing", "Composition"])]

        names = [("Rudo", "Chikwanha", "student@example.com"), ("Tafadzwa", "Ndlovu", "tafadzwa@example.com"),
                 ("Kudakwashe", "Sibanda", "kuda@example.com"), ("Nyasha", "Mutasa", "nyasha@example.com"),
                 ("Tinotenda", "Gumbo", None), ("Chiedza", "Marufu", None), ("Tanaka", "Dube", None),
                 ("Farai", "Mlambo", None), ("Rutendo", "Zhou", None), ("Simba", "Nyoni", None)]
        students = []
        for first, last, email in names:
            s = person(email, first, last, password=bool(email))
            Membership.objects.create(user=s, school=school, role=Role.STUDENT)
            for c in (maths, english):
                Enrollment.objects.create(school_class=c, student=s, status=Status.ACTIVE, requested_by=teacher)
            students.append(s)
        rudo = students[0]

        # Rudo's Family Circle: mother in Johannesburg, father in Leeds, grandmother in Gweru.
        mum = person("parent@example.com", "Chipo", "Chikwanha")
        dad = person("dad@example.com", "Farai", "Chikwanha")
        gran = person("gogo@example.com", "Mavis", "Chikwanha")
        for g, rel in ((mum, "Mother"), (dad, "Father"), (gran, "Grandmother")):
            Membership.objects.create(user=g, school=school, role=Role.GUARDIAN)
            GuardianLink.objects.create(school=school, guardian=g, student=rudo, relationship=rel,
                                        status=Status.ACTIVE, requested_by=g)
        for s in students[1:6]:
            g = person(f"family.{s.first_name.lower()}@example.com", "Parent of", s.first_name)
            Membership.objects.create(user=g, school=school, role=Role.GUARDIAN)
            GuardianLink.objects.create(school=school, guardian=g, student=s, relationship="Parent",
                                        status=Status.ACTIVE, requested_by=g)

        # Waiting for approval (so the Approvals page has something real to show).
        newbie = person("newstudent@example.com", "Ropafadzo", "Chari")
        Membership.objects.create(user=newbie, school=school, role=Role.STUDENT, status=Status.PENDING)
        Enrollment.objects.create(school_class=maths, student=newbie, status=Status.PENDING, requested_by=newbie)
        uncle = person("uncle@example.com", "Blessing", "Ndlovu")
        Membership.objects.create(user=uncle, school=school, role=Role.GUARDIAN, status=Status.PENDING)
        GuardianLink.objects.create(school=school, guardian=uncle, student=students[1], relationship="Uncle",
                                    status=Status.PENDING, requested_by=uncle)

        # Library (small text files written here, so nothing copyrighted is shipped).
        notes = LibraryItem(school_class=maths, title="Solving quadratics by factorising", created_by=teacher,
                            description="Worked steps: move everything to one side, factorise, set each factor to zero.")
        notes.file.save("quadratics-notes.txt", ContentFile(
            b"Solving x^2 - 5x + 6 = 0\n1. Factorise: (x - 2)(x - 3) = 0\n2. So x - 2 = 0 or x - 3 = 0\n3. x = 2 or x = 3\n"),
            save=False)
        notes.capture_file_meta()
        notes.save()
        notes.topics.add(topics["Quadratic equations"])
        idx = LibraryItem(school_class=maths, title="Laws of indices summary", created_by=teacher,
                          description="Multiplying, dividing and powers of powers, with examples.")
        idx.file.save("indices.txt", ContentFile(
            b"a^m x a^n = a^(m+n)\na^m / a^n = a^(m-n)\n(a^m)^n = a^(mn)\na^0 = 1\nExample: 2^3 x 2^4 = 2^7 = 128\n"),
            save=False)
        idx.capture_file_meta()
        idx.save()
        idx.topics.add(topics["Indices"])

        # Questions used for practice and mocks (answers checked by hand).
        def mcq(exam, order, prompt, topic, options, correct, marks=1, explanation=""):
            q = Question.objects.create(exam=exam, order=order, type=Question.Type.MCQ, prompt=prompt, marks=marks,
                                        topic=topics[topic], explanation=explanation)
            for i, o in enumerate(options):
                Choice.objects.create(question=q, text=o, is_correct=(i == correct), order=i)
            return q

        def short(exam, order, prompt, topic, accepted, marks=1, explanation=""):
            return Question.objects.create(exam=exam, order=order, type=Question.Type.SHORT, prompt=prompt,
                                           marks=marks, topic=topics[topic], accepted_answers="\n".join(accepted),
                                           explanation=explanation)

        def paper(exam):
            mcq(exam, 1, "Solve x² − 5x + 6 = 0.", "Quadratic equations",
                ["x = 2 or x = 3", "x = −2 or x = −3", "x = 1 or x = 6", "x = −1 or x = 6"], 0, 2,
                "x² − 5x + 6 = (x − 2)(x − 3), so x = 2 or x = 3.")
            short(exam, 2, "Simplify 2³ × 2⁴. Give your answer as a number.", "Indices", ["128"], 1,
                  "Add the powers: 2⁷ = 128.")
            mcq(exam, 3, "Solve: x + y = 10 and x − y = 4.", "Simultaneous equations",
                ["x = 7, y = 3", "x = 6, y = 4", "x = 3, y = 7", "x = 8, y = 2"], 0, 2,
                "Adding the equations gives 2x = 14, so x = 7 and y = 3.")
            mcq(exam, 4, "Expand (x + 3)(x − 3).", "Expansion and factorisation",
                ["x² − 9", "x² + 9", "x² − 6x − 9", "x² + 6x − 9"], 0, 1, "Difference of two squares.")
            short(exam, 5, "What is 5⁰?", "Indices", ["1"], 1, "Any non-zero number to the power 0 is 1.")
            mcq(exam, 6, "Which value of x satisfies x² = 49 and x < 0?", "Quadratic equations",
                ["−7", "7", "−49", "49"], 0, 1)

        practice = Exam.objects.create(school_class=maths, kind=Exam.Kind.PRACTICE, title="Algebra practice set 1",
                                       is_published=True, created_by=teacher,
                                       instructions="Practise as often as you like. Answers show at the end.")
        paper(practice)
        mock1 = Exam.objects.create(school_class=maths, term=term, kind=Exam.Kind.CLASS_MOCK, title="Mock 1",
                                    time_limit_minutes=30, is_published=True, created_by=teacher,
                                    opens_at=now - timedelta(days=30), closes_at=now - timedelta(days=29))
        paper(mock1)
        mock2 = Exam.objects.create(school_class=maths, term=term, kind=Exam.Kind.CLASS_MOCK, title="Mock 2",
                                    time_limit_minutes=30, is_published=True, created_by=teacher,
                                    opens_at=now - timedelta(days=12), closes_at=now - timedelta(days=11))
        paper(mock2)
        mock3 = Exam.objects.create(school_class=maths, term=term, kind=Exam.Kind.CLASS_MOCK, title="Mock 3",
                                    time_limit_minutes=30, is_published=True, created_by=teacher,
                                    opens_at=now - timedelta(hours=2), closes_at=now + timedelta(days=2))
        paper(mock3)

        def sit(exam, student, skill, when):
            att = Attempt.objects.create(exam=exam, student=student, started_at=when, max_score=exam.total_marks)
            for q in exam.questions.all():
                ok = rnd.random() < skill
                a = Answer(attempt=att, question=q)
                if q.type == Question.Type.MCQ:
                    choices = list(q.choices.all())
                    a.choice = next(c for c in choices if c.is_correct) if ok else rnd.choice(
                        [c for c in choices if not c.is_correct])
                else:
                    a.text = q.accepted_list()[0] if ok else "64"
                auto_mark(a)
                a.save()
            att.submitted_at = when + timedelta(minutes=rnd.randint(14, 28))
            att.recalculate()
            att.save()
            sync_result(att)
            return att

        skills = [0.55, 0.8, 0.7, 0.9, 0.6, 0.75, 0.5, 0.85, 0.65, 0.7]
        for s, k in zip(students, skills):
            sit(mock1, s, k - 0.1, now - timedelta(days=30))
            sit(mock2, s, k, now - timedelta(days=12))
        for ex, when in ((mock1, now - timedelta(days=27)), (mock2, now - timedelta(days=9))):
            ex.results_released, ex.released_at = True, when
            ex.save()
        r = ExamResult.objects.get(exam=mock2, student=rudo)
        r.improvement_topics.set([topics["Quadratic equations"]])
        r.improvement_comment = ("Good progress since Mock 1. Check your factorising: write the factors out before "
                                 "solving, and substitute your answers back to check them.")
        r.updated_by = teacher
        r.save()
        for s in students[1:4]:
            res = ExamResult.objects.get(exam=mock2, student=s)
            res.improvement_comment = "Show your working on every line so method marks can be awarded."
            res.updated_by = teacher
            res.save()
        # Rudo has practised since Mock 2.
        sit(practice, rudo, 0.75, now - timedelta(days=4))
        sit(practice, rudo, 0.9, now - timedelta(days=1))

        # English: an end-of-term paper exam, marks entered by the teacher, not released yet.
        term_exam = Exam.objects.create(school_class=english, term=term, kind=Exam.Kind.TERM,
                                        title="Term 3 examination", out_of=100, is_published=True, created_by=teacher2)
        for s, k in zip(students, skills):
            ExamResult.objects.create(exam=term_exam, student=s, mark=Decimal(int(40 + k * 50)), out_of=100,
                                      updated_by=teacher2)

        # Homework.
        h1 = Homework.objects.create(school_class=maths, title="Exercise 4B: questions 1 to 10", created_by=teacher,
                                     instructions="Solve each quadratic by factorising. Show every step.",
                                     due_at=now + timedelta(days=2, hours=3), max_mark=20)
        h1.topics.add(topics["Quadratic equations"])
        h2 = Homework.objects.create(school_class=maths, title="Indices worksheet", created_by=teacher,
                                     instructions="Complete the worksheet from the library.",
                                     due_at=now - timedelta(days=3), max_mark=10)
        h2.topics.add(topics["Indices"])
        h3 = Homework.objects.create(school_class=english, title="Letter to a pen pal", created_by=teacher2,
                                     instructions="Write a friendly letter of about 250 words describing your town.",
                                     due_at=now + timedelta(days=5), max_mark=25)
        for i, s in enumerate(students[:8]):
            sub = Submission.objects.create(homework=h2, student=s, text="Answers in the photos.",
                                            submitted_at=h2.due_at - timedelta(hours=rnd.randint(2, 40)))
            if i < 5:
                sub.state, sub.mark = Submission.State.RETURNED, Decimal(rnd.randint(5, 10))
                sub.teacher_comment = "Well set out." if sub.mark >= 8 else "Revise the rule for dividing powers."
                sub.marked_by, sub.marked_at = teacher, now - timedelta(days=1)
                sub.save()
        Submission.objects.create(homework=h1, student=students[3], text="Done, see working.",
                                  submitted_at=now - timedelta(hours=5))

        # A notice that needs acknowledging, and a private conversation.
        a = Announcement.objects.create(school=school, school_class=maths, audience=Announcement.Audience.GUARDIANS,
                                        title="Mathematics revision session on Saturday",
                                        body="There is an optional revision session on Saturday from 08:00 to 10:00 "
                                             "in Room 12. Please acknowledge so we know you've seen this.",
                                        requires_ack=True, author=teacher)
        for p in recipients_for(a):
            rec = AnnouncementReceipt(announcement=a, user=p)
            if p in (dad, gran):
                rec.seen_at = now - timedelta(hours=3)
            if p == dad:
                rec.acknowledged_at = now - timedelta(hours=2)
            rec.save()
        t = Thread.objects.create(school=school, student=rudo, subject="Rudo's progress in quadratics",
                                  created_by=teacher)
        t.participants.set([teacher, mum, dad, gran])
        Message.objects.create(thread=t, author=teacher, body="Rudo has improved a lot since Mock 1. The Fix-It Plan "
                               "shows quadratic equations; 20 minutes of practice twice a week would help.")

        # ---------------------------------------------------------------- bursar, fees and payments
        from datetime import time
        from attendance.models import Mark, Register, TimetableSlot
        from fees.models import Charge, Payment
        from fees.services import confirm_payment
        from records.models import StudentActivity
        bursar = person("bursar@example.com", "Tsitsi", "Moyo")
        Membership.objects.create(user=bursar, school=school, role=Role.BURSAR)
        today = timezone.localdate()
        for s in students:
            Charge.objects.create(school=school, student=s, title="Term 3 2026 school fees", category="tuition",
                                  amount=Decimal("450.00"), currency="USD", due_date=today - timedelta(days=30),
                                  term=term, created_by=bursar)
            Charge.objects.create(school=school, student=s, title="Development levy", category="levy",
                                  amount=Decimal("600.00"), currency="ZiG", due_date=today - timedelta(days=20),
                                  term=term, created_by=bursar)
        trip = []
        for s in students[:6]:
            trip.append(Charge.objects.create(school=school, student=s, title="Geography trip to Great Zimbabwe",
                                              category="trip", amount=Decimal("35.00"), currency="USD",
                                              due_date=today + timedelta(days=12), term=term, created_by=bursar,
                                              notes="Includes transport and entry. Leaves 07:00, back by 18:00."))
        for i, s in enumerate(students):
            if i % 3 == 2:
                continue  # some families haven't paid yet
            amt = Decimal("450.00") if i % 3 == 0 else Decimal("200.00")
            p = Payment.objects.create(school=school, student=s, amount=amt, currency="USD",
                                       method=["ecocash", "bank", "cash"][i % 3], reference=f"SAMPLE{1000 + i}",
                                       paid_on=today - timedelta(days=25 - i), submitted_by=bursar)
            confirm_payment(p, bursar)
        Payment.objects.create(school=school, student=rudo, amount=Decimal("35.00"), currency="USD", method="ecocash",
                               reference="SAMPLE-ECO-2291", paid_on=today - timedelta(days=1), for_charge=trip[0],
                               submitted_by=mum, note="Paid for the Great Zimbabwe trip")

        # ---------------------------------------------------------------- sport, clubs, roles and awards
        year = today.year
        for st, kind, title, detail in (
                (rudo, "leadership", "Class monitor", "Form 3 Blue"),
                (rudo, "sport", "Netball", "Goal attack, Under-16 team"),
                (rudo, "club", "Debate club", "Member"),
                (rudo, "award", "Most improved in Mathematics", "Term prize"),
                (students[1], "leadership", "Prefect", "Junior prefect"),
                (students[2], "sport", "Football", "Captain, Under-16 team"),
                (students[3], "award", "Best in English Language", "Form 3")):
            StudentActivity.objects.create(school=school, student=st, kind=kind, title=title, detail=detail,
                                           term=term, year=year, added_by=teacher)

        # ---------------------------------------------------------------- timetable and registers
        for c, slots in ((maths, [(0, time(8, 0), time(9, 10), "Room 12"), (2, time(10, 30), time(11, 40), "Room 12"),
                                  (4, time(8, 0), time(9, 10), "Room 12")]),
                         (english, [(1, time(8, 0), time(9, 10), "Room 7"), (3, time(11, 50), time(13, 0), "Room 7")])):
            for d, a, b, room in slots:
                TimetableSlot.objects.create(school_class=c, day=d, starts=a, ends=b, room=room)
        d = today - timedelta(days=1)
        days_done = 0
        while days_done < 8:
            if d.weekday() < 5:
                reg = Register.objects.create(school_class=maths, date=d, taken_by=teacher)
                for i, st in enumerate(students):
                    status = "present"
                    if (i + days_done) % 11 == 0:
                        status = "absent"
                    elif (i * 3 + days_done) % 13 == 0:
                        status = "late"
                    Mark.objects.create(register=reg, student=st, status=status, family_notified=status != "present")
                days_done += 1
            d -= timedelta(days=1)

        self.stdout.write(self.style.SUCCESS(f"Sample school created: {school.name} (school code {school.code})"))
        self.stdout.write(f"All sample accounts use the password: {PASSWORD}")
        for label, email in (("PledgePoint platform admin", "platform@example.com"), ("School admin", "head@example.com"),
                             ("Teacher (Maths)", "teacher@example.com"), ("Bursar", "bursar@example.com"),
                             ("Student (Rudo)", "student@example.com"),
                             ("Parent (Rudo's mother)", "parent@example.com")):
            self.stdout.write(f"  {label:28} {email}")
