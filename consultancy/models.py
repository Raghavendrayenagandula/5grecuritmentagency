import os
import uuid

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.text import slugify

from .storage import ProtectedMediaStorage
from .validators import validate_phone_number, validate_resume_file, validate_story_photo

CATEGORY_CHOICES = [
    ("IT and software", "IT and software"),
    ("BPO", "BPO"),
    ("Banking and finance", "Banking and finance"),
    ("Healthcare and pharma", "Healthcare and pharma"),
    ("Manufacturing", "Manufacturing"),
    ("Sales and marketing", "Sales and marketing"),
    ("Other", "Other"),
]

EMPLOYMENT_TYPE_CHOICES = [
    ("permanent", "Permanent"),
    ("contract", "Contract"),
    ("bulk", "Bulk Hiring"),
]

INDUSTRY_LIST = [
    {
        "name": "IT and software",
        "description": "Engineering, QA, cloud, product, and technical support roles.",
    },
    {
        "name": "BPO",
        "description": "Customer experience, voice/non-voice operations, and team leads.",
    },
    {
        "name": "Banking and finance",
        "description": "Accounting, compliance, wealth advisory, and operations talent.",
    },
    {
        "name": "Healthcare and pharma",
        "description": "Clinical coordination, medical coding, regulatory, and field roles.",
    },
    {
        "name": "Manufacturing",
        "description": "Plant operations, quality assurance, supply chain, and safety roles.",
    },
    {
        "name": "Sales and marketing",
        "description": "Business development, inside sales, account management, and growth.",
    },
]


def _unique_upload_path(prefix: str, filename: str) -> str:
    ext = os.path.splitext(filename)[1].lower()
    return f"{prefix}/{uuid.uuid4().hex}{ext}"


def application_resume_upload_path(instance, filename: str) -> str:
    return _unique_upload_path("resumes/applications", filename)


def enquiry_resume_upload_path(instance, filename: str) -> str:
    return _unique_upload_path("resumes/enquiries", filename)


def story_photo_upload_path(instance, filename: str) -> str:
    return _unique_upload_path("stories", filename)


class Job(models.Model):
    """Open or closed job requisition managed by consultancy staff."""

    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=190, unique=True, blank=True)
    category = models.CharField(max_length=80, choices=CATEGORY_CHOICES, default="IT and software")
    location = models.CharField(max_length=120, db_index=True)
    employment_type = models.CharField(
        max_length=20,
        choices=EMPLOYMENT_TYPE_CHOICES,
        default="permanent",
    )
    experience = models.CharField(max_length=80, blank=True)
    salary_range = models.CharField(max_length=80, blank=True)
    description = models.TextField()
    requirements = models.TextField(blank=True)
    is_open = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.location})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title)[:160] or "job"
            candidate = base_slug
            counter = 2
            while Job.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base_slug}-{counter}"
                counter += 1
            self.slug = candidate
        super().save(*args, **kwargs)


class JobApplication(models.Model):
    """Candidate application submitted for a specific open job."""

    STATUS_CHOICES = [
        ("new", "New"),
        ("reviewing", "Reviewing"),
        ("shortlisted", "Shortlisted"),
        ("interviewed", "Interviewed"),
        ("hired", "Hired"),
        ("rejected", "Rejected"),
    ]

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="applications")
    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=30, validators=[validate_phone_number])
    cover_note = models.TextField(blank=True)
    resume = models.FileField(
        storage=ProtectedMediaStorage(),
        upload_to=application_resume_upload_path,
        validators=[validate_resume_file],
    )
    resume_original_name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.full_name} -> {self.job.title}"


class SuccessStory(models.Model):
    """Candidate placement story shown on the public site when published."""

    name = models.CharField(max_length=120)
    photo = models.ImageField(
        upload_to=story_photo_upload_path,
        validators=[validate_story_photo],
    )
    job_role = models.CharField(max_length=120)
    company = models.CharField(max_length=120)
    story = models.TextField()
    is_published = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "Success stories"

    def __str__(self) -> str:
        return f"{self.name} - {self.job_role} at {self.company}"


class Review(models.Model):
    """Visitor review requiring staff approval before appearing publicly."""

    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]

    name = models.CharField(max_length=100)
    email = models.EmailField()
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    comment = models.TextField(max_length=1000)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.name} ({self.rating}/5 - {self.status})"


class Enquiry(models.Model):
    """General enquiry from a job seeker or an employer."""

    TYPE_CHOICES = [
        ("job_seeker", "Job Seeker"),
        ("employer", "Employer"),
    ]
    STATUS_CHOICES = [
        ("new", "New"),
        ("contacted", "Contacted"),
        ("in_progress", "In Progress"),
        ("closed", "Closed"),
    ]

    name = models.CharField(max_length=120)
    enquiry_type = models.CharField(max_length=20, choices=TYPE_CHOICES, default="job_seeker")
    phone = models.CharField(max_length=30, validators=[validate_phone_number])
    email = models.EmailField()
    details = models.TextField()
    resume = models.FileField(
        storage=ProtectedMediaStorage(),
        upload_to=enquiry_resume_upload_path,
        blank=True,
        null=True,
        validators=[validate_resume_file],
    )
    resume_original_name = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "Enquiries"

    def __str__(self) -> str:
        return f"{self.name} ({self.get_enquiry_type_display()})"


class SiteSetting(models.Model):
    """Singleton configuration for consultancy contact and social channels."""

    whatsapp_channel_url = models.URLField(blank=True)
    instagram_url = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Site setting"
        verbose_name_plural = "Site settings"

    def __str__(self) -> str:
        return "Site Settings"

    @classmethod
    def get_solo(cls) -> "SiteSetting":
        instance = cls.objects.order_by("pk").first()
        if instance is None:
            instance = cls.objects.create()
        return instance
