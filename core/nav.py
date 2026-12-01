from django.urls import reverse

ITEMS = {
    "today": ("Today", "core:today", "house"),
    "classes": ("Classes", "schools:classes", "book-open"),
    "progress": ("Progress", "assessments:progress", "trending-up"),
    "marking": ("Marking", "learning:marking", "list-checks"),
    "notices": ("Notices", "comms:announcements", "megaphone"),
    "messages": ("Messages", "comms:threads", "message-circle"),
    "people": ("People", "schools:people", "users"),
    "approvals": ("Approvals", "schools:approvals", "user-plus"),
    "school": ("School", "schools:settings", "school"),
    "fees": ("Fees", "fees:home", "wallet"),
    "students": ("Students", "schools:student_search", "search"),
    "attendance": ("Attendance", "attendance:overview", "calendar-check"),
    "timetable": ("Timetable", "attendance:timetable", "calendar-days"),
    "me": ("Me", "core:me", "user"),
    "platform": ("PledgePoint admin", "platformadmin:dashboard", "server"),
}


def nav_for(request):
    roles = getattr(request, "roles", set())
    keys = ["today"]
    staff = "teacher" in roles or "admin" in roles
    if staff:
        keys += ["classes", "marking", "students"]
    if "student" in roles:
        keys += ["classes", "progress", "timetable"]
    if "guardian" in roles:
        keys += ["progress", "timetable"]
    school = getattr(request, "school", None)
    if roles & {"guardian", "admin", "bursar"} or ("student" in roles and school and school.students_see_fees):
        keys += ["fees"]
    if "bursar" in roles:
        keys += ["students"]
    keys += ["notices", "messages"]
    if staff:
        keys += ["approvals"]
    if "admin" in roles:
        keys += ["attendance", "people", "school"]
    keys += ["me"]
    if request.user.is_staff:
        keys += ["platform"]
    seen, out = set(), []
    for k in keys:
        if k in seen:
            continue
        seen.add(k)
        label, name, icon = ITEMS[k]
        out.append({"key": k, "label": label, "url": reverse(name), "icon": icon})
    # The phone tab bar holds five: Today, two role-specific, Messages, Me.
    tab_keys = ["today"]
    if "teacher" in roles or "admin" in roles:
        tab_keys += ["classes", "marking"]
    elif "bursar" in roles:
        tab_keys += ["fees", "students"]
    elif "student" in roles:
        tab_keys += ["classes", "progress"]
    elif "guardian" in roles:
        tab_keys += ["progress", "fees"]
    else:
        tab_keys += ["notices"]
    tab_keys += ["messages", "me"]
    tabs = [i for k in tab_keys for i in out if i["key"] == k]
    return out, tabs


def active_key(request, items):
    path = request.path
    best = None
    for i in items:
        if i["url"] == "/" and path == "/":
            return "today"
        if i["url"] != "/" and path.startswith(i["url"]):
            if best is None or len(i["url"]) > len(best["url"]):
                best = i
    return best["key"] if best else None
