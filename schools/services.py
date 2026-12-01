"""Joining, approving and inviting. Kept apart from views so the same rules apply everywhere (and tests
exercise them directly)."""
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from comms.services import notify
from core.access import is_school_admin, roles_in

from .models import Enrollment, GuardianLink, Invite, Membership, Role, SchoolClass, Status


def ensure_membership(user, school, role, status=Status.ACTIVE):
    m, created = Membership.objects.get_or_create(user=user, school=school, role=role,
                                                  defaults={"status": status})
    if not created and status == Status.ACTIVE and m.status != Status.ACTIVE:
        m.status = Status.ACTIVE
        m.save(update_fields=["status"])
    return m


def school_approvers(school, school_class=None):
    from accounts.models import User
    admins = User.objects.filter(memberships__school=school, memberships__role=Role.ADMIN,
                                 memberships__status=Status.ACTIVE)
    people = set(admins)
    if school_class is not None:
        people |= set(school_class.teachers.all())
    return people


# ---------------------------------------------------------------- requests (self sign-up)
@transaction.atomic
def request_enrollment(student, school_class, requested_by):
    ensure_membership(student, school_class.school, Role.STUDENT, status=Status.PENDING)
    enr, created = Enrollment.objects.get_or_create(
        school_class=school_class, student=student,
        defaults={"status": Status.PENDING, "requested_by": requested_by})
    if not created and enr.status in (Status.DECLINED, Status.REMOVED):
        enr.status, enr.requested_by, enr.decided_by, enr.decided_at = Status.PENDING, requested_by, None, None
        enr.save()
    if enr.status == Status.PENDING:
        notify(school_approvers(school_class.school, school_class), school_class.school, "join_request",
               f"{student} asked to join {school_class.name}", reverse("schools:approvals"))
    return enr


@transaction.atomic
def request_guardian_link(guardian, student, school, relationship, requested_by):
    ensure_membership(guardian, school, Role.GUARDIAN, status=Status.PENDING)
    link, created = GuardianLink.objects.get_or_create(
        school=school, guardian=guardian, student=student,
        defaults={"status": Status.PENDING, "relationship": relationship, "requested_by": requested_by})
    if not created and link.status in (Status.DECLINED, Status.REMOVED):
        link.status, link.relationship, link.requested_by = Status.PENDING, relationship, requested_by
        link.decided_by = link.decided_at = None
        link.save()
    if link.status == Status.PENDING:
        classes = SchoolClass.objects.filter(school=school, enrollments__student=student).distinct()
        people = school_approvers(school)
        for c in classes:
            people |= set(c.teachers.all())
        notify(people, school, "guardian_request", f"{guardian} asked to follow {student} as {relationship or 'guardian'}",
               reverse("schools:approvals"))
    return link


# ---------------------------------------------------------------- deciding
def can_decide_enrollment(user, enr):
    return is_school_admin(user, enr.school_class.school) or enr.school_class.teachers.filter(pk=user.pk).exists()


def can_decide_link(user, link):
    """School admins, or a teacher who already teaches the child (an approved place in their class).
    A guardian who added a brand-new child is approved together with the child's place."""
    if is_school_admin(user, link.school):
        return True
    return SchoolClass.objects.filter(school=link.school, teachers=user, enrollments__student=link.student,
                                      enrollments__status=Status.ACTIVE).exists() and \
        Role.TEACHER in roles_in(user, link.school)


@transaction.atomic
def decide_enrollment(enr, by, approve):
    enr.status = Status.ACTIVE if approve else Status.DECLINED
    enr.decided_by, enr.decided_at = by, timezone.now()
    enr.save()
    school = enr.school_class.school
    if approve:
        ensure_membership(enr.student, school, Role.STUDENT)
        # A guardian who added a child without an account asked for the place and the link together.
        for link in GuardianLink.objects.filter(school=school, student=enr.student, status=Status.PENDING,
                                                requested_by=enr.requested_by).exclude(requested_by=enr.student):
            decide_link(link, by, True)
    text = (f"You're in: {enr.school_class.name} approved your request" if approve
            else f"Your request to join {enr.school_class.name} was declined")
    people = [enr.student] + ([enr.requested_by] if enr.requested_by else [])
    notify(people, school, "join_decision", text, reverse("core:today"), about_student=enr.student)
    return enr


@transaction.atomic
def decide_link(link, by, approve):
    link.status = Status.ACTIVE if approve else Status.DECLINED
    link.decided_by, link.decided_at = by, timezone.now()
    link.save()
    if approve:
        ensure_membership(link.guardian, link.school, Role.GUARDIAN)
    text = (f"You can now follow {link.student} at {link.school}" if approve
            else f"Your request to follow {link.student} at {link.school} was declined")
    notify([link.guardian], link.school, "guardian_decision", text, reverse("core:today"), about_student=link.student)
    return link


def pending_for(user, school):
    """Requests this person can approve in this school."""
    enrollments = Enrollment.objects.filter(school_class__school=school, status=Status.PENDING)
    links = GuardianLink.objects.filter(school=school, status=Status.PENDING)
    if not is_school_admin(user, school):
        if Role.TEACHER not in roles_in(user, school):
            return Enrollment.objects.none(), GuardianLink.objects.none()
        enrollments = enrollments.filter(school_class__teachers=user)
        taught = Enrollment.objects.filter(school_class__school=school, school_class__teachers=user,
                                           status=Status.ACTIVE).values("student_id")
        links = links.filter(student_id__in=taught)
    return (enrollments.select_related("student", "school_class", "requested_by").order_by("created_at"),
            links.select_related("guardian", "student").order_by("created_at"))


# ---------------------------------------------------------------- invitations
def send_invite(invite):
    who = {Role.STUDENT: "a student", Role.GUARDIAN: "a parent or guardian", Role.TEACHER: "a teacher",
           Role.ADMIN: "a school administrator", Role.BURSAR: "the bursar's office (fees)"}[invite.role]
    detail = ""
    if invite.school_class:
        detail = f" in {invite.school_class.name}"
    if invite.role == Role.GUARDIAN and invite.student:
        detail = f", following {invite.student}"
    body = (f"Hello,\n\n{invite.invited_by} has invited you to join {invite.school} on PledgePoint Edu as {who}{detail}.\n\n"
            f"Accept the invitation here (the link works for 14 days):\n{settings.SITE_URL}{invite.get_absolute_url()}\n\n"
            f"If you weren't expecting this, you can ignore this email.")
    send_mail(f"You're invited to {invite.school} on PledgePoint Edu", body, None, [invite.email])


@transaction.atomic
def accept_invite(invite, user):
    school = invite.school
    ensure_membership(user, school, invite.role)
    if invite.role == Role.STUDENT and invite.school_class:
        enr, _ = Enrollment.objects.get_or_create(school_class=invite.school_class, student=user,
                                                  defaults={"status": Status.ACTIVE, "requested_by": invite.invited_by})
        if enr.status != Status.ACTIVE:
            enr.status = Status.ACTIVE
            enr.save(update_fields=["status"])
    if invite.role == Role.TEACHER and invite.school_class:
        invite.school_class.teachers.add(user)
    if invite.role == Role.GUARDIAN and invite.student:
        link, _ = GuardianLink.objects.get_or_create(
            school=school, guardian=user, student=invite.student,
            defaults={"status": Status.ACTIVE, "relationship": invite.relationship, "requested_by": invite.invited_by})
        if link.status != Status.ACTIVE:
            link.status = Status.ACTIVE
            link.save(update_fields=["status"])
    invite.accepted_at, invite.accepted_by = timezone.now(), user
    invite.save(update_fields=["accepted_at", "accepted_by"])
    if invite.role == Role.STUDENT and invite.student_id:
        # Any other login invitation for the same child is now void.
        Invite.objects.filter(role=Role.STUDENT, student_id=invite.student_id, accepted_at__isnull=True).delete()
    if invite.invited_by:
        notify([invite.invited_by], school, "invite_accepted", f"{user} accepted your invitation", "")
    return user
