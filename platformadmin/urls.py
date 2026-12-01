from django.urls import path

from . import views

app_name = "platformadmin"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("schools/new/", views.school_create, name="school_create"),
    path("schools/<int:pk>/", views.school_detail, name="school_detail"),
    path("usage.csv", views.usage_csv, name="usage_csv"),
]
