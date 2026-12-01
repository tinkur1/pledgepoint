from django.urls import path

from . import views

app_name = "fees"

urlpatterns = [
    path("fees/", views.home, name="home"),
    path("fees/students/<int:pk>/", views.statement, name="statement"),
    path("fees/students/<int:pk>/statement.pdf", views.statement_pdf, name="statement_pdf"),
    path("fees/students/<int:pk>/pay/", views.pay, name="pay"),
    path("fees/students/<int:pk>/record/", views.record, name="record"),
    path("fees/payments/pending/", views.pending, name="pending"),
    path("fees/payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path("fees/payments/<int:pk>/receipt.pdf", views.receipt_pdf, name="receipt_pdf"),
    path("fees/charges/new/", views.charge_new, name="charge_new"),
    path("fees/charges/<int:pk>/cancel/", views.charge_cancel, name="charge_cancel"),
    path("fees/balances/", views.balances_list, name="balances"),
    path("fees/settings/", views.payment_settings, name="settings"),
]
