import logging
import os

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import Enquiry, Job, JobApplication, Review, SiteSetting, SuccessStory
from .spam import generate_form_token, verify_form_token

logger = logging.getLogger(__name__)


class SpamProtectedFormMixin(forms.Form):
    """Adds honeypot and signed timing verification to public forms."""

    website = forms.CharField(
        required=False,
        label="Leave this field empty",
        widget=forms.TextInput(
            attrs={
                "class": "hp-field",
                "tabindex": "-1",
                "autocomplete": "off",
                "aria-hidden": "true",
            }
        ),
    )
    form_token = forms.CharField(required=False, widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["form_token"].initial = generate_form_token()

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("website"):
            raise ValidationError("Submission could not be processed. Please try again.")
        verify_form_token(cleaned_data.get("form_token", ""))
        return cleaned_data


class JobApplicationForm(SpamProtectedFormMixin, forms.ModelForm):
    class Meta:
        model = JobApplication
        fields = ["full_name", "email", "phone", "cover_note", "resume"]
        widgets = {
            "full_name": forms.TextInput(attrs={"placeholder": "Your full name"}),
            "email": forms.EmailInput(attrs={"placeholder": "you@example.com"}),
            "phone": forms.TextInput(attrs={"placeholder": "+91 98765 43210"}),
            "cover_note": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Brief summary of your experience and availability (optional)"}
            ),
            "resume": forms.ClearableFileInput(attrs={"accept": ".pdf,.doc,.docx"}),
        }
        labels = {
            "full_name": "Full name",
            "cover_note": "Cover note (optional)",
            "resume": "Resume (PDF, DOC, DOCX, max 2 MB)",
        }

    def save(self, commit=True):
        instance = super().save(commit=False)
        uploaded = self.cleaned_data.get("resume")
        if uploaded:
            instance.resume_original_name = os.path.basename(uploaded.name)[:255]
        if commit:
            instance.save()
        return instance


class ReviewForm(SpamProtectedFormMixin, forms.ModelForm):
    rating = forms.TypedChoiceField(
        choices=[(i, f"{i} Star{'s' if i > 1 else ''}") for i in range(5, 0, -1)],
        coerce=int,
        widget=forms.RadioSelect,
        initial=5,
    )

    class Meta:
        model = Review
        fields = ["name", "email", "rating", "comment"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Your name"}),
            "email": forms.EmailInput(attrs={"placeholder": "you@example.com (never shown publicly)"}),
            "comment": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Share your experience with our team"}
            ),
        }
        labels = {
            "email": "Email (private — never displayed publicly)",
        }


class EnquiryForm(SpamProtectedFormMixin, forms.ModelForm):
    class Meta:
        model = Enquiry
        fields = ["name", "enquiry_type", "phone", "email", "details", "resume"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Your name or company contact"}),
            "enquiry_type": forms.Select(),
            "phone": forms.TextInput(attrs={"placeholder": "+91 98765 43210"}),
            "email": forms.EmailInput(attrs={"placeholder": "you@example.com"}),
            "details": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Tell us the role you are seeking or hiring needs"}
            ),
            "resume": forms.ClearableFileInput(attrs={"accept": ".pdf,.doc,.docx"}),
        }
        labels = {
            "enquiry_type": "I am a",
            "resume": "Resume (optional — PDF, DOC, DOCX, max 2 MB)",
        }

    def save(self, commit=True):
        instance = super().save(commit=False)
        uploaded = self.cleaned_data.get("resume")
        if uploaded:
            instance.resume_original_name = os.path.basename(uploaded.name)[:255]
        if commit:
            instance.save()
        return instance


class StaffLoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={"placeholder": "Staff username", "autofocus": True})
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Password"})
    )


class StaffPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label="Email address",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"placeholder": "staff@example.com", "autocomplete": "email", "autofocus": True}
        ),
    )

    def get_users(self, email):
        """Only allow password reset emails for active staff or superuser accounts."""
        User = get_user_model()
        email_field_name = User.get_email_field_name()
        active_staff = list(
            User._default_manager.filter(
                Q(is_staff=True) | Q(is_superuser=True),
                is_active=True,
                **{f"{email_field_name}__iexact": email.strip()},
            )
        )
        usable_users = [user for user in active_staff if user.has_usable_password()]
        if not usable_users:
            logger.info("Password reset requested, but no active staff account matched the submitted email.")
        else:
            logger.info("Password reset matched %d active staff account(s).", len(usable_users))
        return iter(usable_users)


class StaffSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].widget.attrs.setdefault("placeholder", "Enter a strong new password")
        self.fields["new_password2"].widget.attrs.setdefault("placeholder", "Re-enter the new password")


class AdminRegistrationForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={"placeholder": "admin@example.com"}),
    )
    first_name = forms.CharField(
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "First name (optional)"}),
    )
    last_name = forms.CharField(
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Last name (optional)"}),
    )
    is_superuser = forms.BooleanField(
        required=False,
        initial=False,
        label="Grant superuser privileges",
        help_text="Superusers can register, deactivate, and delete other admin accounts.",
    )

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ["username", "first_name", "last_name", "email", "is_superuser"]
        widgets = {
            "username": forms.TextInput(attrs={"placeholder": "e.g. priya.hr", "autofocus": True}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].widget.attrs.setdefault("placeholder", "Enter a strong password")
        self.fields["password2"].widget.attrs.setdefault("placeholder", "Re-enter the password")

    def clean_username(self):
        username = self.cleaned_data.get("username", "").strip()
        User = get_user_model()
        if username and User.objects.filter(username__iexact=username).exists():
            raise ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        User = get_user_model()
        if email and User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data.get("first_name", "").strip()
        user.last_name = self.cleaned_data.get("last_name", "").strip()
        user.is_staff = True
        user.is_active = True
        user.is_superuser = bool(self.cleaned_data.get("is_superuser"))
        if commit:
            user.save()
        return user


class JobForm(forms.ModelForm):
    class Meta:
        model = Job
        fields = [
            "title",
            "category",
            "location",
            "employment_type",
            "experience",
            "salary_range",
            "description",
            "requirements",
            "is_open",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Senior Backend Engineer"}),
            "location": forms.TextInput(attrs={"placeholder": "e.g. Bengaluru / Hybrid"}),
            "experience": forms.TextInput(attrs={"placeholder": "e.g. 2–5 years"}),
            "salary_range": forms.TextInput(attrs={"placeholder": "e.g. 8–12 LPA (optional)"}),
            "description": forms.Textarea(attrs={"rows": 5}),
            "requirements": forms.Textarea(attrs={"rows": 4}),
        }


class SuccessStoryForm(forms.ModelForm):
    class Meta:
        model = SuccessStory
        fields = ["name", "photo", "job_role", "company", "story", "is_published"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "Candidate name"}),
            "job_role": forms.TextInput(attrs={"placeholder": "Placed role"}),
            "company": forms.TextInput(attrs={"placeholder": "Company name"}),
            "story": forms.Textarea(attrs={"rows": 4}),
            "photo": forms.ClearableFileInput(attrs={"accept": ".jpg,.jpeg,.png"}),
        }
        labels = {
            "photo": "Candidate photo (JPG or PNG, max 2 MB)",
        }


class SiteSettingForm(forms.ModelForm):
    class Meta:
        model = SiteSetting
        fields = [
            "whatsapp_channel_url",
            "instagram_url",
            "linkedin_url",
            "email",
            "phone",
            "address",
        ]
        widgets = {
            "whatsapp_channel_url": forms.URLInput(attrs={"placeholder": "https://whatsapp.com/channel/..."}),
            "instagram_url": forms.URLInput(attrs={"placeholder": "https://instagram.com/..."}),
            "linkedin_url": forms.URLInput(attrs={"placeholder": "https://linkedin.com/company/..."}),
            "email": forms.EmailInput(attrs={"placeholder": "contact@5grecruitmentagency.com"}),
            "phone": forms.TextInput(attrs={"placeholder": "+91 98765 43210"}),
            "address": forms.Textarea(attrs={"rows": 3, "placeholder": "Office street address, city, postal code"}),
        }
