from django.conf import settings


def pledgepoint(request):
    ctx = {"SCHOOL": getattr(request, "school", None), "ROLES": getattr(request, "roles", set()),
           "SCHOOLS": getattr(request, "schools", []), "DEPLOYMENT_MODE": settings.DEPLOYMENT_MODE,
           "unread_count": 0}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from comms.models import Notification
        ctx["unread_count"] = Notification.objects.filter(user=user, read_at__isnull=True).count()
        roles = ctx["ROLES"]
        ctx["IS_ADMIN"] = "admin" in roles
        ctx["IS_TEACHER"] = "teacher" in roles
        ctx["IS_STUDENT"] = "student" in roles
        ctx["IS_GUARDIAN"] = "guardian" in roles
        ctx["IS_STAFF"] = bool(roles & {"admin", "teacher"})
        ctx["IS_BURSAR"] = "bursar" in roles
        ctx["IS_FINANCE"] = bool(roles & {"admin", "bursar"})
        from core.nav import active_key, nav_for
        nav, tabs = nav_for(request)
        ctx["NAV"], ctx["TABS"], ctx["NAV_ACTIVE"] = nav, tabs, active_key(request, nav)
        tab_keys = {t["key"] for t in tabs}
        ctx["MORE_NAV"] = [i for i in nav if i["key"] not in tab_keys]
    return ctx
