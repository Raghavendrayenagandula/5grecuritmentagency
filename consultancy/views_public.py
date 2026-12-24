from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import EnquiryForm, JobApplicationForm, ReviewForm
from .models import CATEGORY_CHOICES, INDUSTRY_LIST, Job, Review, SuccessStory
from .spam import is_rate_limited


def _home_context(request, review_form=None, enquiry_form=None):
    initial_enquiry_type = request.GET.get("type", "")
    if enquiry_form is None:
        initial = {}
        if initial_enquiry_type in {"job_seeker", "employer"}:
            initial["enquiry_type"] = initial_enquiry_type
        enquiry_form = EnquiryForm(initial=initial)

    if review_form is None:
        review_form = ReviewForm()

    featured_jobs = Job.objects.filter(is_open=True)[:6]
    stories = SuccessStory.objects.filter(is_published=True)[:6]
    approved_reviews = Review.objects.filter(status="approved")[:12]

    return {
        "featured_jobs": featured_jobs,
        "stories": stories,
        "reviews": approved_reviews,
        "industries": INDUSTRY_LIST,
        "review_form": review_form,
        "enquiry_form": enquiry_form,
    }


def home(request):
    """Public landing page."""
    return render(request, "consultancy/home.html", _home_context(request))


@require_POST
def submit_review(request):
    """Handle visitor review submission; held pending until staff approval."""
    if is_rate_limited(request, scope="review", limit=5, window_seconds=300):
        messages.error(request, "Too many submissions in a short time. Please try again in a few minutes.")
        return redirect(f"{reverse('home')}#reviews")

    form = ReviewForm(request.POST)
    if form.is_valid():
        review = form.save(commit=False)
        review.status = "pending"
        review.save()
        messages.success(
            request,
            "Thank you for your feedback. Your review has been received and will appear once approved.",
        )
        return redirect(f"{reverse('home')}#reviews")

    messages.error(request, "Please check the highlighted fields in the review form.")
    return render(request, "consultancy/home.html", _home_context(request, review_form=form))


@require_POST
def submit_enquiry(request):
    """Handle general enquiry from job seekers or employers."""
    if is_rate_limited(request, scope="enquiry", limit=8, window_seconds=300):
        messages.error(request, "Too many enquiries submitted recently. Please try again shortly.")
        return redirect(f"{reverse('home')}#contact")

    form = EnquiryForm(request.POST, request.FILES)
    if form.is_valid():
        form.save()
        messages.success(
            request,
            "Your enquiry has been submitted. Our consultancy team will get in touch soon.",
        )
        return redirect(f"{reverse('home')}#contact")

    messages.error(request, "Please check the highlighted fields in the enquiry form.")
    return render(request, "consultancy/home.html", _home_context(request, enquiry_form=form))


def job_list(request):
    """Searchable and filterable list of open jobs."""
    jobs_qs = Job.objects.filter(is_open=True)

    query = request.GET.get("q", "").strip()
    location = request.GET.get("location", "").strip()
    category = request.GET.get("category", "").strip()

    if query:
        jobs_qs = jobs_qs.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(requirements__icontains=query)
            | Q(location__icontains=query)
            | Q(category__icontains=query)
        )
    if location:
        jobs_qs = jobs_qs.filter(location__iexact=location)
    if category:
        jobs_qs = jobs_qs.filter(category=category)

    available_locations = (
        Job.objects.filter(is_open=True)
        .values_list("location", flat=True)
        .distinct()
        .order_by("location")
    )

    paginator = Paginator(jobs_qs, 9)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "consultancy/job_list.html",
        {
            "page_obj": page_obj,
            "jobs": page_obj.object_list,
            "query": query,
            "selected_location": location,
            "selected_category": category,
            "locations": available_locations,
            "categories": [choice[0] for choice in CATEGORY_CHOICES],
        },
    )


def job_detail(request, slug):
    """Job detail page with application form and resume upload."""
    job = get_object_or_404(Job, slug=slug)

    if request.method == "POST":
        if not job.is_open:
            messages.error(request, "This position is currently closed and no longer accepting applications.")
            return redirect("job_detail", slug=job.slug)

        if is_rate_limited(request, scope="apply", limit=8, window_seconds=300):
            messages.error(request, "Too many applications submitted recently. Please wait a few minutes.")
            return redirect("job_detail", slug=job.slug)

        form = JobApplicationForm(request.POST, request.FILES)
        if form.is_valid():
            application = form.save(commit=False)
            application.job = job
            application.save()
            messages.success(
                request,
                f"Your application for {job.title} has been received. Our team will review your resume and reach out.",
            )
            return redirect("job_detail", slug=job.slug)
        messages.error(request, "Please fix the highlighted errors before submitting your application.")
    else:
        form = JobApplicationForm()

    return render(
        request,
        "consultancy/job_detail.html",
        {
            "job": job,
            "form": form,
        },
    )
