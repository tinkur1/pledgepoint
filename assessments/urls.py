from django.urls import path

from . import views

app_name = "assessments"

urlpatterns = [
    path("classes/<int:pk>/papers/new/", views.exam_create, name="exam_create"),
    path("classes/<int:pk>/results/", views.class_results, name="class_results"),
    path("papers/<int:pk>/", views.exam_detail, name="exam_detail"),
    path("papers/<int:pk>/edit/", views.exam_edit, name="exam_edit"),
    path("papers/<int:pk>/questions/new/", views.question_form, name="question_add"),
    path("papers/<int:pk>/questions/<int:qpk>/", views.question_form, name="question_edit"),
    path("papers/<int:pk>/questions/<int:qpk>/delete/", views.question_delete, name="question_delete"),
    path("papers/<int:pk>/publish/", views.exam_publish, name="exam_publish"),
    path("papers/<int:pk>/take/", views.take, name="take"),
    path("papers/<int:pk>/results/", views.results_entry, name="results_entry"),
    path("papers/<int:pk>/release/", views.release, name="release"),
    path("attempts/<int:pk>/", views.attempt_result, name="attempt_result"),
    path("attempts/<int:pk>/mark/", views.attempt_mark, name="attempt_mark"),
    path("progress/", views.progress, name="progress"),
    path("students/<int:pk>/report.pdf", views.report_pdf, name="report_pdf"),
    path("classes/<int:pk>/results.csv", views.class_results_csv, name="class_results_csv"),
]
