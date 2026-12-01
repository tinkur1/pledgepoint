from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("classes/<int:pk>/register/", views.take_register, name="register"),
    path("classes/<int:pk>/timetable/", views.class_timetable, name="class_timetable"),
    path("attendance/", views.overview, name="overview"),
    path("attendance/export.csv", views.export_csv, name="export"),
    path("timetable/", views.timetable, name="timetable"),
]
