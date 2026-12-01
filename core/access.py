"""Who may see and do what. Every view checks access through these functions, so the rules live in one
place. Principle: data belongs to one school, and only people with an active, approved relationship to
a class or student can see it. PledgePoint platform staff manage schools and usage, not pupils' work."""
from django.core.exceptions import PermissionDenied
from django.db.models import Q

from accounts.models import User
from schools.models import Enrollment, GuardianLink, Membership, Role, SchoolClass, Status


def roles_in(user, school):
    if not user.is_authenticated or school is None:
        return set()
    return set(Membership.objects.filter(user=user, school=school, status=Status.ACTIVE)
               .values_list("role", flat=True))


def is_school_admin(user, school):
    return Role.ADMIN in roles_in(user, school)


def is_teacher_of(user, school_class):
    return school_class.teachers.filter(pk=user.pk).exists() and Role.TEACHER in roles_in(user, school_class.school)


def can_manage_class(user, school_class):
    return is_teacher_of(user, school_class) or is_school_admin(user, school_class.school)


def is_student_in(user, school_class):
    return Enrollment.objects.filter(school_class=school_class, student=user, status=Status.ACTIVE).exists()


def children_of(user, school):
    """Students this guardian follows (approved links only) in this school."""
    return User.objects.filter(guardian_links__guardian=user, guardian_links__school=school,
                               guardian_links__status=Status.ACTIVE).distinct()


def is_guardian_of(user, student, school):
    return GuardianLink.objects.filter(guardian=user, student=student, school=school,
                                       status=Status.ACTIVE).exists()


def guardians_of(student, school):
    return User.objects.filter(children_links__student=student, children_links__school=school,
                               children_links__status=Status.ACTIVE).distinct()


def can_view_class(user, school_class):
    if can_manage_class(user, school_class) or is_student_in(user, school_class):
        return True
    return Enrollment.objects.filter(
        school_class=school_class, status=Status.ACTIVE,
        student__guardian_links__guardian=user, student__guardian_links__status=Status.ACTIVE,
        student__guardian_links__school=school_class.school).exists()


def can_view_student(user, student, school):
    if user.pk == student.pk:
        return True
    if is_guardian_of(user, student, school):
        return True
    if is_school_admin(user, school):
        return Membership.objects.filter(user=student, school=school).exists()
    return SchoolClass.objects.filter(school=school, teachers=user, enrollments__student=student,
                                      enrollments__status=Status.ACTIVE).exists() and \
        Role.TEACHER in roles_in(user, school)


def teaches_student(user, student, school):
    return SchoolClass.objects.filter(school=school, teachers=user, enrollments__student=student,
                                      enrollments__status=Status.ACTIVE).exists()


def visible_classes(user, school):
    if school is None:
        return SchoolClass.objects.none()
    roles = roles_in(user, school)
    if Role.ADMIN in roles:
        return SchoolClass.objects.filter(school=school, is_archived=False)
    q = Q(pk__in=[])
    if Role.TEACHER in roles:
        q |= Q(teachers=user)
    if Role.STUDENT in roles:
        q |= Q(enrollments__student=user, enrollments__status=Status.ACTIVE)
    if Role.GUARDIAN in roles:
        kids = children_of(user, school)
        q |= Q(enrollments__student__in=kids, enrollments__status=Status.ACTIVE)
    return SchoolClass.objects.filter(q, school=school, is_archived=False).distinct()


def student_classes(student, school):
    return SchoolClass.objects.filter(school=school, enrollments__student=student,
                                      enrollments__status=Status.ACTIVE, is_archived=False).distinct()


def require(condition):
    if not condition:
        raise PermissionDenied


def can_use_thread(user, thread):
    """Being a participant isn't enough: the relationship must still exist (a removed guardian or a
    teacher no longer teaching the child loses access to the conversation)."""
    if not thread.participants.filter(pk=user.pk).exists():
        return False
    school, student = thread.school, thread.student
    if user.pk == student.pk:
        return Membership.objects.filter(user=user, school=school, role=Role.STUDENT, status=Status.ACTIVE).exists()
    return is_guardian_of(user, student, school) or is_school_admin(user, school) or (
        Role.TEACHER in roles_in(user, school) and teaches_student(user, student, school))


# ---------------------------------------------------------------- fees and student records
def is_finance(user, school):
    """School admins and the bursar's office handle fees. Teachers do not see families' finances."""
    return bool(roles_in(user, school) & {Role.ADMIN, Role.BURSAR})


def can_see_fees(user, student, school):
    if is_finance(user, school):
        return Membership.objects.filter(user=student, school=school, role=Role.STUDENT).exists()
    if is_guardian_of(user, student, school):
        return True
    return user.pk == student.pk and school.students_see_fees


def is_staff_of_student(user, student, school):
    """School admins, or teachers who teach the student now."""
    if is_school_admin(user, school):
        return Membership.objects.filter(user=student, school=school).exists()
    return Role.TEACHER in roles_in(user, school) and teaches_student(user, student, school)


def school_students(school):
    return User.objects.filter(memberships__school=school, memberships__role=Role.STUDENT,
                               memberships__status=Status.ACTIVE).distinct()
