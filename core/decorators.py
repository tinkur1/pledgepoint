from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def school_required(view):
    """Signed in and an active member of at least one school."""
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.school is None:
            return redirect("core:today")
        return view(request, *args, **kwargs)
    return wrapper


def roles_required(*roles):
    def deco(view):
        @school_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not (set(roles) & request.roles):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return deco


staff_required = roles_required("teacher", "admin")
admin_required = roles_required("admin")
finance_required = roles_required("admin", "bursar")
search_required = roles_required("admin", "teacher", "bursar")
