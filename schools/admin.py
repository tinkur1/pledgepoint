from django.contrib import admin

from .models import Enrollment, GradeBand, GuardianLink, Invite, Membership, School, SchoolClass, Term, Topic

admin.site.register([GradeBand, Term, Topic])


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "country", "hosting", "is_active", "is_sample"]


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "school", "role", "status"]
    list_filter = ["role", "status", "school"]


@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin):
    list_display = ["name", "school", "subject", "board", "code"]


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display = ["student", "school_class", "status"]


@admin.register(GuardianLink)
class GuardianLinkAdmin(admin.ModelAdmin):
    list_display = ["guardian", "student", "school", "status"]


@admin.register(Invite)
class InviteAdmin(admin.ModelAdmin):
    list_display = ["email", "school", "role", "created_at", "accepted_at"]
