from django.urls import path

from . import views

app_name = "schools"

urlpatterns = [
    path("classes/", views.classes, name="classes"),
    path("classes/new/", views.class_create, name="class_create"),
    path("classes/<int:pk>/", views.class_detail, name="class_detail"),
    path("classes/<int:pk>/edit/", views.class_edit, name="class_edit"),
    path("classes/<int:pk>/people/", views.class_people, name="class_people"),
    path("classes/<int:pk>/people/<int:student_pk>/family/", views.invite_guardian, name="invite_guardian"),
    path("classes/<int:pk>/people/<int:student_pk>/remove/", views.remove_student, name="remove_student"),
    path("classes/<int:pk>/topics/", views.class_topics, name="class_topics"),
    path("approvals/", views.approvals, name="approvals"),
    path("students/", views.student_search, name="student_search"),
    path("students/<int:pk>/", views.student_detail, name="student_detail"),
    path("family-links/<int:pk>/remove/", views.remove_link, name="remove_link"),
    path("invites/<int:pk>/cancel/", views.cancel_invite, name="cancel_invite"),
    path("school/people/", views.people, name="people"),
    path("school/", views.school_settings, name="settings"),
]
