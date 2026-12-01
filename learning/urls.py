from django.urls import path

from . import views

app_name = "learning"

urlpatterns = [
    path("classes/<int:pk>/homework/new/", views.homework_create, name="homework_create"),
    path("homework/<int:pk>/", views.homework_detail, name="homework_detail"),
    path("submissions/<int:pk>/", views.submission_mark, name="submission_mark"),
    path("submissions/<int:pk>/work.pdf", views.submission_pdf, name="submission_pdf"),
    path("homework/<int:pk>/sheet.pdf", views.homework_sheet_pdf, name="homework_pdf"),
    path("marking/", views.marking, name="marking"),
    path("classes/<int:pk>/library/", views.library, name="library"),
    path("library/<int:pk>/delete/", views.library_delete, name="library_delete"),
]
