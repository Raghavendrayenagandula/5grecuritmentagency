import logging
import os
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.views import PasswordResetView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import (
    AdminRegistrationForm,
    JobForm,
    SiteSettingForm,
    StaffLoginForm,
    StaffPasswordResetForm,
    SuccessStoryForm,
)
from .models import Enquiry, Job, JobApplication, Review, SiteSetting, SuccessStory
from .spam import is_rate_limited

User = get_user_model()
logger = logging.getLogger(__name__)


def staff_required(view_func):
    """Restrict /manage/ views strictly to authenticated staff users."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            login_url = reverse("manage_login")
            return redirect(f"{login_url}?next={request.get_full_path()}")
        if not request.user.is_staff:
            return HttpResponseForbidden("Staff permission is required to access this area.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def superuser_required(view_func):
    """Restrict admin account management views strictly to superusers."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            login_url = reverse("manage_login")
            return redirect(f"{login_url}?next={request.get_full_path()}")
        if not (request.user.is_staff and request.user.is_superuser):
            return HttpResponseForbidden("Superuser permission is required to access this area.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def manage_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect("manage_dashboard")

    form = StaffLoginForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        if not user.is_staff:
            form.add_error(None, "Only staff accounts can sign in to the management panel.")
        else:
            login(request, user)
            next_url = request.POST.get("next") or request.GET.get("next") or ""
            if next_url and url_has_allowed_host_and_scheme(
                next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                return redirect(next_url)
            return redirect("manage_dashboard")

    return render(
        request,
        "consultancy/manage/login.html",
        {
            "form": form,
            "next": request.POST.get("next") or request.GET.get("next", ""),
        },
    )


@require_POST
def manage_logout(request):
    logout(request)
    messages.info(request, "You have signed out of the staff panel.")
    return redirect("manage_login")


class StaffPasswordResetView(PasswordResetView):
    """Rate-limited staff password reset request view."""

    form_class = StaffPasswordResetForm
    template_name = "consultancy/manage/password_reset_form.html"
    email_template_name = "consultancy/manage/password_reset_email.txt"
    html_email_template_name = "consultancy/manage/password_reset_email.html"
    subject_template_name = "consultancy/manage/password_reset_subject.txt"
    success_url = reverse_lazy("manage_password_reset_done")

    def post(self, request, *args, **kwargs):
        if is_rate_limited(request, scope="password_reset", limit=5, window_seconds=300):
            messages.error(request, "Too many reset requests. Please wait a few minutes and try again.")
            form = self.get_form()
            return self.render_to_response(self.get_context_data(form=form))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except Exception:
            logger.exception("Failed to send staff password reset email.")
            messages.error(
                self.request,
                "Could not send the password reset email right now. Please check the server email configuration and try again.",
            )
            return self.render_to_response(self.get_context_data(form=form))


@staff_required
def dashboard(request):
    context = {
        "open_jobs_count": Job.objects.filter(is_open=True).count(),
        "total_jobs_count": Job.objects.count(),
        "applications_count": JobApplication.objects.count(),
        "enquiries_count": Enquiry.objects.count(),
        "pending_reviews_count": Review.objects.filter(status="pending").count(),
        "published_stories_count": SuccessStory.objects.filter(is_published=True).count(),
        "recent_applications": JobApplication.objects.select_related("job")[:5],
        "recent_enquiries": Enquiry.objects.all()[:5],
    }
    return render(request, "consultancy/manage/dashboard.html", context)


@staff_required
def manage_jobs(request):
    qs = Job.objects.all()
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(location__icontains=q) | Q(category__icontains=q))
    if status_filter == "open":
        qs = qs.filter(is_open=True)
    elif status_filter == "closed":
        qs = qs.filter(is_open=False)

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "consultancy/manage/jobs_list.html",
        {"page_obj": page_obj, "jobs": page_obj.object_list, "q": q, "status_filter": status_filter},
    )


@staff_required
def manage_job_create(request):
    form = JobForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        job = form.save()
        messages.success(request, f"Job '{job.title}' created.")
        return redirect("manage_jobs")
    return render(
        request,
        "consultancy/manage/job_form.html",
        {"form": form, "is_edit": False},
    )


@staff_required
def manage_job_edit(request, pk):
    job = get_object_or_404(Job, pk=pk)
    form = JobForm(request.POST or None, instance=job)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Job '{job.title}' updated.")
        return redirect("manage_jobs")
    return render(
        request,
        "consultancy/manage/job_form.html",
        {"form": form, "job": job, "is_edit": True},
    )


@staff_required
@require_POST
def manage_job_toggle(request, pk):
    job = get_object_or_404(Job, pk=pk)
    job.is_open = not job.is_open
    job.save(update_fields=["is_open", "updated_at"])
    state_label = "reopened" if job.is_open else "closed"
    messages.success(request, f"Job '{job.title}' has been {state_label}.")
    return redirect("manage_jobs")


@staff_required
@require_POST
def manage_job_delete(request, pk):
    job = get_object_or_404(Job, pk=pk)
    title = job.title
    for app in job.applications.all():
        if app.resume:
            app.resume.delete(save=False)
    job.delete()
    messages.success(request, f"Job '{title}' deleted.")
    return redirect("manage_jobs")


@staff_required
def manage_stories(request):
    stories = SuccessStory.objects.all()
    return render(request, "consultancy/manage/stories_list.html", {"stories": stories})


@staff_required
def manage_story_create(request):
    form = SuccessStoryForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        story = form.save()
        messages.success(request, f"Success story for {story.name} added.")
        return redirect("manage_stories")
    return render(
        request,
        "consultancy/manage/story_form.html",
        {"form": form, "is_edit": False},
    )


@staff_required
def manage_story_edit(request, pk):
    story = get_object_or_404(SuccessStory, pk=pk)
    old_photo_name = story.photo.name if story.photo else ""
    form = SuccessStoryForm(request.POST or None, request.FILES or None, instance=story)
    if request.method == "POST" and form.is_valid():
        updated = form.save()
        if "photo" in form.changed_data and old_photo_name and old_photo_name != updated.photo.name:
            updated.photo.storage.delete(old_photo_name)
        messages.success(request, f"Success story for {updated.name} updated.")
        return redirect("manage_stories")
    return render(
        request,
        "consultancy/manage/story_form.html",
        {"form": form, "story": story, "is_edit": True},
    )


@staff_required
@require_POST
def manage_story_toggle(request, pk):
    story = get_object_or_404(SuccessStory, pk=pk)
    story.is_published = not story.is_published
    story.save(update_fields=["is_published"])
    state_label = "published" if story.is_published else "hidden"
    messages.success(request, f"Story for {story.name} is now {state_label}.")
    return redirect("manage_stories")


@staff_required
@require_POST
def manage_story_delete(request, pk):
    story = get_object_or_404(SuccessStory, pk=pk)
    name = story.name
    if story.photo:
        story.photo.delete(save=False)
    story.delete()
    messages.success(request, f"Success story for {name} deleted.")
    return redirect("manage_stories")


@staff_required
def manage_reviews(request):
    status_filter = request.GET.get("status", "").strip()
    qs = Review.objects.all()
    if status_filter in {"pending", "approved", "rejected"}:
        qs = qs.filter(status=status_filter)
    return render(
        request,
        "consultancy/manage/reviews_list.html",
        {"reviews": qs, "status_filter": status_filter},
    )


@staff_required
@require_POST
def manage_review_status(request, pk):
    review = get_object_or_404(Review, pk=pk)
    new_status = request.POST.get("status", "")
    if new_status not in {"approved", "rejected", "pending"}:
        messages.error(request, "Invalid review status.")
        return redirect("manage_reviews")
    review.status = new_status
    review.save(update_fields=["status"])
    messages.success(request, f"Review by {review.name} marked as {new_status}.")
    return redirect("manage_reviews")


@staff_required
@require_POST
def manage_review_delete(request, pk):
    review = get_object_or_404(Review, pk=pk)
    name = review.name
    review.delete()
    messages.success(request, f"Review by {name} deleted.")
    return redirect("manage_reviews")


@staff_required
def manage_applications(request):
    qs = JobApplication.objects.select_related("job").all()
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(
            Q(full_name__icontains=q)
            | Q(email__icontains=q)
            | Q(phone__icontains=q)
            | Q(job__title__icontains=q)
        )
    if status_filter in dict(JobApplication.STATUS_CHOICES):
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "consultancy/manage/applications_list.html",
        {
            "page_obj": page_obj,
            "applications": page_obj.object_list,
            "q": q,
            "status_filter": status_filter,
            "status_choices": JobApplication.STATUS_CHOICES,
        },
    )


@staff_required
@require_POST
def manage_application_status(request, pk):
    application = get_object_or_404(JobApplication, pk=pk)
    new_status = request.POST.get("status", "")
    if new_status in dict(JobApplication.STATUS_CHOICES):
        application.status = new_status
        application.save(update_fields=["status"])
        messages.success(request, f"Application status for {application.full_name} updated.")
    else:
        messages.error(request, "Invalid application status.")
    return redirect("manage_applications")


@staff_required
def manage_enquiries(request):
    qs = Enquiry.objects.all()
    q = request.GET.get("q", "").strip()
    enquiry_type = request.GET.get("type", "").strip()
    status_filter = request.GET.get("status", "").strip()

    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(email__icontains=q)
            | Q(phone__icontains=q)
            | Q(details__icontains=q)
        )
    if enquiry_type in dict(Enquiry.TYPE_CHOICES):
        qs = qs.filter(enquiry_type=enquiry_type)
    if status_filter in dict(Enquiry.STATUS_CHOICES):
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "consultancy/manage/enquiries_list.html",
        {
            "page_obj": page_obj,
            "enquiries": page_obj.object_list,
            "q": q,
            "enquiry_type": enquiry_type,
            "status_filter": status_filter,
            "type_choices": Enquiry.TYPE_CHOICES,
            "status_choices": Enquiry.STATUS_CHOICES,
        },
    )


@staff_required
@require_POST
def manage_enquiry_status(request, pk):
    enquiry = get_object_or_404(Enquiry, pk=pk)
    new_status = request.POST.get("status", "")
    if new_status in dict(Enquiry.STATUS_CHOICES):
        enquiry.status = new_status
        enquiry.save(update_fields=["status"])
        messages.success(request, f"Enquiry status for {enquiry.name} updated.")
    else:
        messages.error(request, "Invalid enquiry status.")
    return redirect("manage_enquiries")


def _serve_protected_resume(file_field, original_name: str):
    if not file_field or not file_field.name:
        raise Http404("No resume attached.")
    if not file_field.storage.exists(file_field.name):
        raise Http404("Resume file not found.")
    download_name = os.path.basename(original_name or file_field.name)
    response = FileResponse(file_field.open("rb"), as_attachment=True, filename=download_name)
    response["X-Content-Type-Options"] = "nosniff"
    return response


@staff_required
def download_application_resume(request, pk):
    application = get_object_or_404(JobApplication, pk=pk)
    return _serve_protected_resume(application.resume, application.resume_original_name)


@staff_required
def download_enquiry_resume(request, pk):
    enquiry = get_object_or_404(Enquiry, pk=pk)
    return _serve_protected_resume(enquiry.resume, enquiry.resume_original_name)


@staff_required
def manage_settings(request):
    instance = SiteSetting.get_solo()
    form = SiteSettingForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Site settings updated.")
        return redirect("manage_settings")
    return render(request, "consultancy/manage/settings.html", {"form": form})


@superuser_required
def manage_admins(request):
    qs = User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).order_by(
        "-is_superuser", "-is_active", "username"
    )
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
        )
    return render(
        request,
        "consultancy/manage/admins_list.html",
        {"admins": qs, "q": q},
    )


@superuser_required
def manage_admin_create(request):
    form = AdminRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        admin_user = form.save()
        role_label = "Superuser" if admin_user.is_superuser else "Staff admin"
        messages.success(request, f"{role_label} account '{admin_user.username}' registered.")
        return redirect("manage_admins")
    return render(
        request,
        "consultancy/manage/admin_form.html",
        {"form": form},
    )


@superuser_required
@require_POST
def manage_admin_toggle(request, pk):
    admin_user = get_object_or_404(User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)), pk=pk)
    if admin_user.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("manage_admins")
    if (
        admin_user.is_active
        and admin_user.is_superuser
        and User.objects.filter(is_superuser=True, is_active=True).exclude(pk=admin_user.pk).count() == 0
    ):
        messages.error(request, "Cannot deactivate the last active superuser account.")
        return redirect("manage_admins")
    admin_user.is_active = not admin_user.is_active
    admin_user.save(update_fields=["is_active"])
    state_label = "activated" if admin_user.is_active else "deactivated"
    messages.success(request, f"Admin account '{admin_user.username}' has been {state_label}.")
    return redirect("manage_admins")


@superuser_required
@require_POST
def manage_admin_delete(request, pk):
    admin_user = get_object_or_404(User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)), pk=pk)
    if admin_user.pk == request.user.pk:
        messages.error(request, "You cannot delete your own account.")
        return redirect("manage_admins")
    if (
        admin_user.is_superuser
        and admin_user.is_active
        and User.objects.filter(is_superuser=True, is_active=True).exclude(pk=admin_user.pk).count() == 0
    ):
        messages.error(request, "Cannot delete the last active superuser account.")
        return redirect("manage_admins")
    username = admin_user.username
    admin_user.delete()
    messages.success(request, f"Admin account '{username}' deleted.")
    return redirect("manage_admins")
