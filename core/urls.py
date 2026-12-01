from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.today, name="today"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/<int:pk>/", views.notification_open, name="notification_open"),
    path("switch-school/", views.switch_school, name="switch_school"),
    path("me/", views.me, name="me"),
    path("files/<str:kind>/<int:pk>/", views.protected_file, name="file"),
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="sw"),
    path("offline/", views.offline, name="offline"),
    path("healthz", views.health, name="health"),
]
