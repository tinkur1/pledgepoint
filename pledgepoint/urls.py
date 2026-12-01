from django.conf import settings
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "PledgePoint Edu technical admin"
admin.site.site_title = "PledgePoint Edu"

urlpatterns = [
    path("", include("core.urls")),
    path("", include("accounts.urls")),
    path("", include("schools.urls")),
    path("", include("learning.urls")),
    path("", include("assessments.urls")),
    path("", include("comms.urls")),
    path("", include("records.urls")),
    path("", include("attendance.urls")),
    path("", include("fees.urls")),
    path("platform/", include("platformadmin.urls")),
    path(settings.ADMIN_PATH, admin.site.urls),
]

handler403 = "core.errors.forbidden"
handler404 = "core.errors.not_found"
handler500 = "core.errors.server_error"
