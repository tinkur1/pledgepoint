from django.urls import path

from . import views

app_name = "records"

urlpatterns = [
    path("students/<int:pk>/activities/new/", views.activity_add, name="activity_add"),
    path("activities/<int:pk>/delete/", views.activity_delete, name="activity_delete"),
]
