from django.urls import path

from . import views

app_name = "comms"

urlpatterns = [
    path("notices/", views.announcements, name="announcements"),
    path("notices/new/", views.announcement_create, name="announcement_create"),
    path("notices/<int:pk>/", views.announcement_detail, name="announcement_detail"),
    path("messages/", views.threads, name="threads"),
    path("messages/new/", views.thread_create, name="thread_create"),
    path("messages/<int:pk>/", views.thread_detail, name="thread_detail"),
]
