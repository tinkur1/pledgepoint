from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from schools.models import Invite, Role
from schools.services import accept_invite, request_enrollment, request_guardian_link

from . import forms
from .models import User

# 10 wrong passwords for one account from one connection, or 60 wrong passwords in total from one
# connection (a whole school can share one internet address), then a 15-minute pause.
MAX_FAILS, MAX_FAILS_PER_IP, WINDOW = 10, 60, 15 * 60


def _client_ip(request):
    # Caddy (deploy/Caddyfile) replaces X-Forwarded-For with the real client address; the last entry is
    # the one added by our own proxy, so it can't be spoofed by the client.
    return request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "")).split(",")[-1].strip()


def _safe_next(request, fallback="core:today"):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
        return nxt
    return reverse(fallback)


def login_view(request):
    if request.user.is_authenticated:
        return redirect("core:today")
    form = forms.LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        ip = _client_ip(request)
        key, ip_key = f"login-fails:{email}:{ip}", f"login-fails-ip:{ip}"
        if cache.get(key, 0) >= MAX_FAILS or cache.get(ip_key, 0) >= MAX_FAILS_PER_IP:
            form.add_error(None, "Too many attempts. Wait 15 minutes, or reset your password.")
        else:
            user = authenticate(request, email=email, password=form.cleaned_data["password"])
            if user is None:
                cache.set(key, cache.get(key, 0) + 1, WINDOW)
                cache.set(ip_key, cache.get(ip_key, 0) + 1, WINDOW)
                form.add_error(None, "That email and password don't match. Check them, or reset your password.")
            else:
                cache.delete(key)
                login(request, user)
                return redirect(_safe_next(request))
    return render(request, "accounts/login.html", {"form": form, "next": request.GET.get("next", "")})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("accounts:login")


# ---------------------------------------------------------------- invitations
def invite_view(request, token):
    invite = get_object_or_404(Invite.objects.select_related("school", "school_class", "student"), token=token)
    if not invite.is_usable:
        return render(request, "accounts/invite_used.html", {"invite": invite}, status=410)

    existing = User.objects.filter(email__iexact=invite.email).first()
    # A child added without email gets their own login through a student invite aimed at their record.
    target_child = invite.student if invite.role == Role.STUDENT and invite.student else None

    if request.user.is_authenticated:
        if request.user.email and request.user.email.lower() == invite.email:
            if request.method == "POST":
                accept_invite(invite, request.user)
                messages.success(request, f"Welcome to {invite.school}.")
                request.session["school_id"] = invite.school_id
                return redirect("core:today")
            return render(request, "accounts/invite_confirm.html", {"invite": invite})
        return render(request, "accounts/invite_wrong_account.html", {"invite": invite})

    if target_child and (target_child.can_log_in or (existing and existing.pk != target_child.pk)):
        # The child already has a login (another invitation was accepted first), or the address now
        # belongs to someone else: this link must never set a password on the account.
        return render(request, "accounts/invite_used.html", {"invite": invite}, status=410)

    if existing and not target_child:
        messages.info(request, "You already have an account. Sign in to accept the invitation.")
        return redirect(f"{reverse('accounts:login')}?next={invite.get_absolute_url()}")

    form = forms.InviteAccountForm(request.POST or None, invite_email=invite.email)
    if target_child:
        form.fields["first_name"].initial = target_child.first_name
        form.fields["last_name"].initial = target_child.last_name
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            d = form.cleaned_data
            if target_child:
                user = User.objects.select_for_update().get(pk=target_child.pk)
                if user.can_log_in or Invite.objects.select_for_update().get(pk=invite.pk).accepted_at:
                    return render(request, "accounts/invite_used.html", {"invite": invite}, status=410)
                user.email, user.first_name, user.last_name = invite.email, d["first_name"], d["last_name"]
                user.set_password(d["password"])
                user.save()
            else:
                user = form.create_user()
            accept_invite(invite, user)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        request.session["school_id"] = invite.school_id
        messages.success(request, f"Welcome to {invite.school}.")
        return redirect("core:today")
    return render(request, "accounts/invite_register.html", {"invite": invite, "form": form})


# ---------------------------------------------------------------- self sign-up
def join_view(request):
    return render(request, "accounts/join.html")


def join_student(request):
    form_cls = forms.StudentJoinExistingForm if request.user.is_authenticated else forms.StudentJoinForm
    form = form_cls(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = request.user if request.user.is_authenticated else form.create_user()
            request_enrollment(user, form.cleaned_data["school_class"], requested_by=user)
        if not request.user.is_authenticated:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Request sent. Your teacher will approve it, and you'll get a notification.")
        return redirect("core:today")
    return render(request, "accounts/join_student.html", {"form": form})


def join_guardian(request):
    """Step 1: the guardian's own account (skipped when signed in). Step 2: add a child."""
    if request.user.is_authenticated:
        return redirect("accounts:add_child")
    form = forms.AccountFields(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.create_user()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, "Account created. Now add your child.")
        return redirect("accounts:add_child")
    return render(request, "accounts/join_guardian.html", {"form": form})


@login_required
def add_child(request):
    mode = request.POST.get("mode") or request.GET.get("mode") or "code"
    code_form = forms.GuardianWithCodeForm(request.POST if mode == "code" and request.method == "POST" else None)
    new_form = forms.GuardianNewChildForm(request.POST if mode == "new" and request.method == "POST" else None)
    if request.method == "POST":
        if mode == "code" and code_form.is_valid():
            d = code_form.cleaned_data
            if d["child"].pk == request.user.pk:
                code_form.add_error("family_code", "That's your own Family code. Enter your child's.")
            else:
                request_guardian_link(request.user, d["child"], d["school"], d["relationship"], requested_by=request.user)
                messages.success(request, f"Request sent. The school will confirm you can follow {d['child'].first_name}.")
                return redirect("core:today")
        elif mode == "new" and new_form.is_valid():
            d = new_form.cleaned_data
            with transaction.atomic():
                child = User.objects.create_user(email=None, password=None, first_name=d["child_first_name"].strip(),
                                                 last_name=d["child_last_name"].strip(), added_by=request.user)
                request_enrollment(child, d["school_class"], requested_by=request.user)
                request_guardian_link(request.user, child, d["school"], d["relationship"], requested_by=request.user)
            messages.success(request, f"Request sent. {child.first_name}'s teacher will approve it.")
            return redirect("core:today")
    return render(request, "accounts/add_child.html", {"mode": mode, "code_form": code_form, "new_form": new_form})
