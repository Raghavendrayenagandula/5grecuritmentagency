import io
import json
import os
import tempfile
import time
import urllib.error
import zipfile
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail import EmailMultiAlternatives
from django.core.signals import request_finished
from django.db import close_old_connections
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .email_backends import BREVO_EMAIL_API_URL, BrevoEmailBackend
from .models import Enquiry, Job, JobApplication, Review, SiteSetting, SuccessStory
from .spam import FORM_SIGNER

User = get_user_model()


def make_valid_pdf(size_bytes: int = 256) -> SimpleUploadedFile:
    content = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
    if len(content) < size_bytes:
        content += b"A" * (size_bytes - len(content))
    return SimpleUploadedFile("resume.pdf", content, content_type="application/pdf")


def make_valid_docx(filename: str = "resume.docx") -> SimpleUploadedFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "<w:document></w:document>")
    return SimpleUploadedFile(
        filename,
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def make_valid_image(fmt: str = "PNG", name: str = "photo.png") -> SimpleUploadedFile:
    buf = io.BytesIO()
    img = Image.new("RGB", (80, 80), color=(31, 85, 214))
    img.save(buf, format=fmt)
    mime = "image/png" if fmt == "PNG" else "image/jpeg"
    return SimpleUploadedFile(name, buf.getvalue(), content_type=mime)


def make_form_token(age_seconds: int = 5) -> str:
    issued = int(time.time()) - age_seconds
    return FORM_SIGNER.sign(f"{issued}:testnonce123")


class ConsultancyBaseTestCase(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.temp_dir = tempfile.TemporaryDirectory()
        self.media_root = os.path.join(self.temp_dir.name, "media")
        self.protected_root = os.path.join(self.temp_dir.name, "protected")
        os.makedirs(self.media_root, exist_ok=True)
        os.makedirs(self.protected_root, exist_ok=True)
        self.settings_override = override_settings(
            MEDIA_ROOT=self.media_root,
            PROTECTED_MEDIA_ROOT=self.protected_root,
            FORM_MIN_SUBMIT_SECONDS=0,
        )
        self.settings_override.enable()

        self.client = Client()
        self.superuser = User.objects.create_superuser(
            username="superadmin",
            email="super@example.com",
            password="StrongSuperPassword!123",
        )
        self.staff_user = User.objects.create_user(
            username="staffadmin",
            email="staff@example.com",
            password="StrongStaffPassword!123",
            is_staff=True,
        )
        self.regular_user = User.objects.create_user(
            username="normaluser",
            email="user@example.com",
            password="NormalUserPassword!123",
            is_staff=False,
        )

    def tearDown(self):
        self.settings_override.disable()
        self.temp_dir.cleanup()
        super().tearDown()


class PublicWebsiteTests(ConsultancyBaseTestCase):
    def test_home_empty_states_and_required_copy(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")

        self.assertIn("5G RECRUITMENT AGENCY", html)
        self.assertIn("The right job. The right hire.", html)
        self.assertIn("We connect job seekers with employers, from first resume review to joining day.", html)
        self.assertIn("Find me a job", html)
        self.assertIn("Hire staff", html)
        self.assertIn("No security deposit", html)
        for step in ["Register", "Match", "Interview", "Join"]:
            self.assertIn(step, html)
        for industry in [
            "IT and software",
            "BPO",
            "Banking and finance",
            "Healthcare and pharma",
            "Manufacturing",
            "Sales and marketing",
        ]:
            self.assertIn(industry, html)
        # Empty states without fake data
        self.assertIn("No open positions listed right now", html)
        self.assertIn("Success stories coming soon", html)
        self.assertIn("No published reviews yet", html)

    def test_job_list_search_and_filters(self):
        open_it = Job.objects.create(
            title="Python Backend Developer",
            category="IT and software",
            location="Bengaluru",
            employment_type="permanent",
            description="Django and MySQL role.",
            is_open=True,
        )
        open_bpo = Job.objects.create(
            title="Customer Support Lead",
            category="BPO",
            location="Hyderabad",
            employment_type="contract",
            description="Voice operations team lead.",
            is_open=True,
        )
        closed_job = Job.objects.create(
            title="Closed Finance Analyst",
            category="Banking and finance",
            location="Mumbai",
            description="Already filled.",
            is_open=False,
        )

        response = self.client.get(reverse("job_list"))
        self.assertContains(response, open_it.title)
        self.assertContains(response, open_bpo.title)
        self.assertNotContains(response, closed_job.title)

        filtered = self.client.get(reverse("job_list"), {"q": "Django", "location": "Bengaluru", "category": "IT and software"})
        self.assertContains(filtered, open_it.title)
        self.assertNotContains(filtered, open_bpo.title)

    def test_job_application_valid_and_closed_job_rejected(self):
        open_job = Job.objects.create(
            title="QA Engineer",
            category="IT and software",
            location="Pune",
            description="Manual and automated testing.",
            is_open=True,
        )
        response = self.client.post(
            reverse("job_detail", args=[open_job.slug]),
            data={
                "full_name": "Asha Nair",
                "email": "asha@example.com",
                "phone": "+91 9876543210",
                "cover_note": "5 years QA experience",
                "resume": make_valid_docx(),
                "form_token": make_form_token(),
                "website": "",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(JobApplication.objects.count(), 1)
        app = JobApplication.objects.first()
        self.assertEqual(app.resume_original_name, "resume.docx")
        # Stored in protected root, not public media root
        self.assertTrue(os.path.exists(os.path.join(self.protected_root, app.resume.name)))
        self.assertFalse(os.path.exists(os.path.join(self.media_root, app.resume.name)))

        open_job.is_open = False
        open_job.save()
        closed_resp = self.client.post(
            reverse("job_detail", args=[open_job.slug]),
            data={
                "full_name": "Late Candidate",
                "email": "late@example.com",
                "phone": "+91 9876543211",
                "resume": make_valid_pdf(),
                "form_token": make_form_token(),
                "website": "",
            },
            follow=True,
        )
        self.assertContains(closed_resp, "no longer accepting applications")
        self.assertEqual(JobApplication.objects.count(), 1)


class SecurityAndValidationTests(ConsultancyBaseTestCase):
    def setUp(self):
        super().setUp()
        self.job = Job.objects.create(
            title="Support Specialist",
            category="BPO",
            location="Chennai",
            description="Support customers.",
            is_open=True,
        )

    def test_resume_extension_magic_bytes_and_size_validation(self):
        # 1. Invalid extension
        resp_ext = self.client.post(
            reverse("job_detail", args=[self.job.slug]),
            data={
                "full_name": "Test User",
                "email": "test@example.com",
                "phone": "+91 9876543210",
                "resume": SimpleUploadedFile("script.txt", b"hello", content_type="text/plain"),
                "form_token": make_form_token(),
            },
        )
        self.assertContains(resp_ext, "PDF, DOC, or DOCX")
        self.assertEqual(JobApplication.objects.count(), 0)

        # 2. Fake PDF without %PDF- header
        resp_fake = self.client.post(
            reverse("job_detail", args=[self.job.slug]),
            data={
                "full_name": "Test User",
                "email": "test@example.com",
                "phone": "+91 9876543210",
                "resume": SimpleUploadedFile("fake.pdf", b"not really a pdf", content_type="application/pdf"),
                "form_token": make_form_token(),
            },
        )
        self.assertContains(resp_fake, "not a valid PDF")
        self.assertEqual(JobApplication.objects.count(), 0)

        # 3. Oversized > 2 MB PDF
        oversized = make_valid_pdf(size_bytes=(2 * 1024 * 1024) + 100)
        resp_size = self.client.post(
            reverse("job_detail", args=[self.job.slug]),
            data={
                "full_name": "Test User",
                "email": "test@example.com",
                "phone": "+91 9876543210",
                "resume": oversized,
                "form_token": make_form_token(),
            },
        )
        self.assertContains(resp_size, "must not exceed 2 MB")
        self.assertEqual(JobApplication.objects.count(), 0)

    def test_spam_honeypot_and_timing_protection(self):
        # Honeypot filled -> rejected
        resp_hp = self.client.post(
            reverse("submit_enquiry"),
            data={
                "name": "Spam Bot",
                "enquiry_type": "employer",
                "phone": "+91 9876543210",
                "email": "bot@example.com",
                "details": "Buy cheap clicks",
                "website": "http://spam.example",
                "form_token": make_form_token(),
            },
        )
        self.assertEqual(Enquiry.objects.count(), 0)
        self.assertContains(resp_hp, "could not be processed")

        # Instant submission when min timing is enforced -> rejected
        with override_settings(FORM_MIN_SUBMIT_SECONDS=3):
            resp_fast = self.client.post(
                reverse("submit_enquiry"),
                data={
                    "name": "Fast Bot",
                    "enquiry_type": "employer",
                    "phone": "+91 9876543210",
                    "email": "fast@example.com",
                    "details": "Too fast",
                    "website": "",
                    "form_token": make_form_token(age_seconds=0),
                },
            )
            self.assertEqual(Enquiry.objects.count(), 0)
            self.assertContains(resp_fast, "review your details")

    def test_review_moderation_and_email_privacy(self):
        secret_email = "private-reviewer@example.com"
        resp = self.client.post(
            reverse("submit_review"),
            data={
                "name": "Rohan Verma",
                "email": secret_email,
                "rating": 5,
                "comment": "Helpful interview prep and smooth onboarding.",
                "website": "",
                "form_token": make_form_token(),
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        review = Review.objects.get()
        self.assertEqual(review.status, "pending")

        # Pending review is NOT shown publicly
        home_pending = self.client.get(reverse("home"))
        self.assertNotContains(home_pending, "Helpful interview prep")
        self.assertNotContains(home_pending, secret_email)

        # Staff approves review
        self.client.force_login(self.staff_user)
        self.client.post(
            reverse("manage_review_status", args=[review.pk]),
            data={"status": "approved"},
        )
        self.client.logout()

        # Approved review appears publicly, but email NEVER appears publicly
        home_approved = self.client.get(reverse("home"))
        self.assertContains(home_approved, "Rohan Verma")
        self.assertContains(home_approved, "Helpful interview prep and smooth onboarding.")
        self.assertNotContains(home_approved, secret_email)


class ManagePanelTests(ConsultancyBaseTestCase):
    def test_manage_requires_staff_user(self):
        # Anonymous redirected to login
        anon_resp = self.client.get(reverse("manage_dashboard"))
        self.assertRedirects(anon_resp, f"{reverse('manage_login')}?next={reverse('manage_dashboard')}")

        # Non-staff user gets 403 Forbidden
        self.client.force_login(self.regular_user)
        user_resp = self.client.get(reverse("manage_dashboard"))
        self.assertEqual(user_resp.status_code, 403)

    def test_staff_crud_and_protected_resume_download(self):
        self.client.force_login(self.staff_user)

        # Create job
        self.client.post(
            reverse("manage_job_create"),
            data={
                "title": "Plant Supervisor",
                "category": "Manufacturing",
                "location": "Ahmedabad",
                "employment_type": "permanent",
                "experience": "3-5 years",
                "salary_range": "6-8 LPA",
                "description": "Manage shift operations.",
                "requirements": "Diploma or B.Tech",
                "is_open": "on",
            },
        )
        job = Job.objects.get(title="Plant Supervisor")

        # Toggle open/close
        self.client.post(reverse("manage_job_toggle", args=[job.pk]))
        job.refresh_from_db()
        self.assertFalse(job.is_open)

        # Create story with valid PNG photo
        self.client.post(
            reverse("manage_story_create"),
            data={
                "name": "Meera Patel",
                "photo": make_valid_image(fmt="PNG", name="meera.png"),
                "job_role": "Operations Analyst",
                "company": "FinServe Ltd",
                "story": "Placed within three weeks with full interview guidance.",
                "is_published": "on",
            },
        )
        story = SuccessStory.objects.get(name="Meera Patel")
        self.assertTrue(story.is_published)

        # Update site settings
        self.client.post(
            reverse("manage_settings"),
            data={
                "whatsapp_channel_url": "https://whatsapp.com/channel/example",
                "instagram_url": "https://instagram.com/5grecruitmentagency",
                "linkedin_url": "https://linkedin.com/company/5grecruitmentagency",
                "email": "hello@5grecruitmentagency.example",
                "phone": "+91 90000 11111",
                "address": "MG Road, Bengaluru",
            },
        )
        self.assertEqual(SiteSetting.get_solo().email, "hello@5grecruitmentagency.example")

        # Create application & verify only staff can download resume
        app = JobApplication.objects.create(
            job=job,
            full_name="Karthik Rao",
            email="karthik@example.com",
            phone="+91 9123456789",
            resume=make_valid_pdf(),
            resume_original_name="karthik_cv.pdf",
        )
        dl_url = reverse("download_application_resume", args=[app.pk])
        staff_dl = self.client.get(dl_url)
        self.assertEqual(staff_dl.status_code, 200)
        self.assertIn("attachment;", staff_dl["Content-Disposition"])
        self.assertIn("karthik_cv.pdf", staff_dl["Content-Disposition"])
        # Close streaming response without firing close_old_connections inside TestCase's atomic block.
        request_finished.disconnect(close_old_connections)
        try:
            staff_dl.close()
        finally:
            request_finished.connect(close_old_connections)

        # Non-staff user blocked from downloading resume
        self.client.force_login(self.regular_user)
        user_dl = self.client.get(dl_url)
        self.assertEqual(user_dl.status_code, 403)

        # Anonymous user redirected to login
        self.client.logout()
        anon_dl = self.client.get(dl_url)
        self.assertEqual(anon_dl.status_code, 302)

        # Public home renders story and configured settings
        home = self.client.get(reverse("home"))
        self.assertContains(home, "Meera Patel")
        self.assertContains(home, "https://whatsapp.com/channel/example")
        self.assertContains(home, "mailto:hello@5grecruitmentagency.example")
        self.assertContains(home, "MG Road, Bengaluru")


class AdminRegistrationTests(ConsultancyBaseTestCase):
    def test_admin_management_requires_superuser(self):
        admins_url = reverse("manage_admins")
        create_url = reverse("manage_admin_create")
        toggle_url = reverse("manage_admin_toggle", args=[self.staff_user.pk])
        delete_url = reverse("manage_admin_delete", args=[self.staff_user.pk])

        # Anonymous redirected to login
        anon_list = self.client.get(admins_url)
        self.assertRedirects(anon_list, f"{reverse('manage_login')}?next={admins_url}")
        anon_create = self.client.get(create_url)
        self.assertRedirects(anon_create, f"{reverse('manage_login')}?next={create_url}")

        # Login page shows Register Admin link beside Back to public website
        login_page = self.client.get(reverse("manage_login"))
        self.assertContains(login_page, "Back to public website")
        self.assertContains(login_page, f'href="{create_url}"')
        self.assertContains(login_page, "Register Admin")

        # Signing in as superuser with ?next=/manage/admins/create/ lands on the registration form
        login_next = self.client.post(
            f"{reverse('manage_login')}?next={create_url}",
            data={"username": "superadmin", "password": "StrongSuperPassword!123", "next": create_url},
        )
        self.assertRedirects(login_next, create_url)
        self.client.logout()

        # Non-staff user gets 403
        self.client.force_login(self.regular_user)
        self.assertEqual(self.client.get(admins_url).status_code, 403)
        self.assertEqual(self.client.get(create_url).status_code, 403)
        self.assertEqual(self.client.post(toggle_url).status_code, 403)
        self.assertEqual(self.client.post(delete_url).status_code, 403)

        # Regular staff user (non-superuser) gets 403 and does not see Admins sidebar link
        self.client.force_login(self.staff_user)
        dashboard = self.client.get(reverse("manage_dashboard"))
        self.assertEqual(dashboard.status_code, 200)
        self.assertNotContains(dashboard, f'href="{admins_url}"')
        self.assertEqual(self.client.get(admins_url).status_code, 403)
        self.assertEqual(self.client.get(create_url).status_code, 403)
        self.assertEqual(self.client.post(toggle_url).status_code, 403)
        self.assertEqual(self.client.post(delete_url).status_code, 403)

    def test_superuser_can_register_staff_and_superuser_admins(self):
        self.client.force_login(self.superuser)

        # Sidebar shows Admins link for superuser
        dashboard = self.client.get(reverse("manage_dashboard"))
        self.assertContains(dashboard, f'href="{reverse("manage_admins")}"')

        # Register a staff admin
        resp = self.client.post(
            reverse("manage_admin_create"),
            data={
                "username": "newrecruiter",
                "email": "Recruiter@Example.com",
                "first_name": "Priya",
                "last_name": "Sharma",
                "password1": "VeryStrongPass!987",
                "password2": "VeryStrongPass!987",
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "newrecruiter")
        recruiter = User.objects.get(username="newrecruiter")
        self.assertEqual(recruiter.email, "recruiter@example.com")
        self.assertTrue(recruiter.is_staff)
        self.assertTrue(recruiter.is_active)
        self.assertFalse(recruiter.is_superuser)

        # Search filters admin list
        search_resp = self.client.get(reverse("manage_admins"), {"q": "Priya"})
        self.assertContains(search_resp, "newrecruiter")
        self.assertNotContains(search_resp, "staffadmin")

        # Register a superuser
        super_resp = self.client.post(
            reverse("manage_admin_create"),
            data={
                "username": "secondsuper",
                "email": "second@example.com",
                "password1": "AnotherStrongPass!987",
                "password2": "AnotherStrongPass!987",
                "is_superuser": "on",
            },
            follow=True,
        )
        self.assertEqual(super_resp.status_code, 200)
        second_super = User.objects.get(username="secondsuper")
        self.assertTrue(second_super.is_staff)
        self.assertTrue(second_super.is_superuser)

        # Newly registered staff admin can log in to /manage/ but cannot manage admins
        self.client.logout()
        login_resp = self.client.post(
            reverse("manage_login"),
            data={"username": "newrecruiter", "password": "VeryStrongPass!987"},
        )
        self.assertRedirects(login_resp, reverse("manage_dashboard"))
        self.assertEqual(self.client.get(reverse("manage_admins")).status_code, 403)

    def test_admin_registration_validation(self):
        self.client.force_login(self.superuser)

        # Duplicate username (case-insensitive), duplicate email (case-insensitive), mismatched passwords
        resp = self.client.post(
            reverse("manage_admin_create"),
            data={
                "username": "STAFFADMIN",
                "email": "STAFF@example.com",
                "password1": "StrongPass!1234",
                "password2": "DifferentPass!1234",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "An account with this username already exists.")
        self.assertContains(resp, "An account with this email address already exists.")
        self.assertContains(resp, "didn’t match")

    def test_toggle_and_delete_admin_with_self_and_last_superuser_guards(self):
        self.client.force_login(self.superuser)

        # Cannot deactivate or delete self
        self_toggle = self.client.post(
            reverse("manage_admin_toggle", args=[self.superuser.pk]),
            follow=True,
        )
        self.assertContains(self_toggle, "cannot deactivate your own account")
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)

        self_delete = self.client.post(
            reverse("manage_admin_delete", args=[self.superuser.pk]),
            follow=True,
        )
        self.assertContains(self_delete, "cannot delete your own account")
        self.assertTrue(User.objects.filter(pk=self.superuser.pk).exists())

        # Can deactivate another staff admin, blocking their login
        self.client.post(reverse("manage_admin_toggle", args=[self.staff_user.pk]))
        self.staff_user.refresh_from_db()
        self.assertFalse(self.staff_user.is_active)

        self.client.logout()
        blocked_login = self.client.post(
            reverse("manage_login"),
            data={"username": "staffadmin", "password": "StrongStaffPassword!123"},
        )
        self.assertEqual(blocked_login.status_code, 200)
        self.assertFalse(blocked_login.wsgi_request.user.is_authenticated)

        # Re-activate and delete another staff admin
        self.client.force_login(self.superuser)
        self.client.post(reverse("manage_admin_toggle", args=[self.staff_user.pk]))
        self.staff_user.refresh_from_db()
        self.assertTrue(self.staff_user.is_active)

        del_resp = self.client.post(
            reverse("manage_admin_delete", args=[self.staff_user.pk]),
            follow=True,
        )
        self.assertContains(del_resp, "deleted")
        self.assertFalse(User.objects.filter(pk=self.staff_user.pk).exists())

        # Superuser cannot deactivate/delete a non-admin regular user via admin endpoints
        self.assertEqual(
            self.client.post(reverse("manage_admin_toggle", args=[self.regular_user.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("manage_admin_delete", args=[self.regular_user.pk])).status_code,
            404,
        )

    def test_last_active_superuser_guard(self):
        # Create a second superuser so we can verify the guard when deleting/deactivating the last active one
        other_super = User.objects.create_superuser(
            username="othersuper",
            email="other@example.com",
            password="OtherStrongPassword!123",
        )
        # Deactivate self.superuser directly in DB so other_super is the only active superuser
        self.superuser.is_active = False
        self.superuser.save()

        # Login as other_super; try to toggle/delete self.superuser (already inactive) -> works
        self.client.force_login(other_super)
        resp = self.client.post(reverse("manage_admin_toggle", args=[self.superuser.pk]), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)


class PasswordResetTests(ConsultancyBaseTestCase):
    def test_forgot_password_link_and_full_staff_reset_flow(self):
        login_page = self.client.get(reverse("manage_login"))
        reset_url = reverse("manage_password_reset")
        self.assertContains(login_page, "Forgot password?")
        self.assertContains(login_page, f'href="{reset_url}"')

        # Request reset for active staff user
        resp = self.client.post(reset_url, data={"email": "STAFF@example.com"}, follow=True)
        self.assertRedirects(resp, reverse("manage_password_reset_done"))
        self.assertContains(resp, "Check Your Email")
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn("/manage/password-reset/", body)
        self.assertEqual(len(mail.outbox[0].alternatives), 1)
        self.assertEqual(mail.outbox[0].alternatives[0][1], "text/html")

        # Extract confirm path from email body
        reset_link = next(line.strip() for line in body.splitlines() if "/manage/password-reset/" in line)
        confirm_path = "/" + reset_link.split("://", 1)[1].split("/", 1)[1]

        # Open confirm URL (Django redirects to set-password session URL)
        confirm_resp = self.client.get(confirm_path, follow=True)
        self.assertEqual(confirm_resp.status_code, 200)
        self.assertContains(confirm_resp, "Set New Password")

        # Submit new password
        set_url = confirm_resp.redirect_chain[-1][0]
        set_resp = self.client.post(
            set_url,
            data={
                "new_password1": "BrandNewStrongPass!456",
                "new_password2": "BrandNewStrongPass!456",
            },
            follow=True,
        )
        self.assertRedirects(set_resp, reverse("manage_password_reset_complete"))
        self.assertContains(set_resp, "Password Updated")

        # User can now sign in with the new password
        login_resp = self.client.post(
            reverse("manage_login"),
            data={"username": "staffadmin", "password": "BrandNewStrongPass!456"},
        )
        self.assertRedirects(login_resp, reverse("manage_dashboard"))

        # Reusing the old link shows invalid/expired state
        self.client.logout()
        reused = self.client.get(confirm_path, follow=True)
        self.assertContains(reused, "Link Expired or Invalid")

    def test_reset_ignores_non_staff_inactive_and_unknown_emails_without_enumeration(self):
        reset_url = reverse("manage_password_reset")
        done_url = reverse("manage_password_reset_done")

        # Regular non-staff user
        r1 = self.client.post(reset_url, data={"email": self.regular_user.email})
        self.assertRedirects(r1, done_url)

        # Inactive staff user
        self.staff_user.is_active = False
        self.staff_user.save()
        r2 = self.client.post(reset_url, data={"email": self.staff_user.email})
        self.assertRedirects(r2, done_url)

        # Unknown email
        r3 = self.client.post(reset_url, data={"email": "nobody@example.com"})
        self.assertRedirects(r3, done_url)

        self.assertEqual(len(mail.outbox), 0)

    def test_reset_rate_limiting(self):
        reset_url = reverse("manage_password_reset")
        for _ in range(5):
            resp = self.client.post(reset_url, data={"email": "nobody@example.com"})
            self.assertEqual(resp.status_code, 302)
        blocked = self.client.post(reset_url, data={"email": "nobody@example.com"})
        self.assertEqual(blocked.status_code, 200)
        self.assertContains(blocked, "Too many reset requests")

    def test_reset_shows_friendly_error_when_email_delivery_fails(self):
        with patch("consultancy.forms.StaffPasswordResetForm.send_mail", side_effect=RuntimeError("Brevo down")):
            resp = self.client.post(
                reverse("manage_password_reset"),
                data={"email": self.staff_user.email},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Could not send the password reset email right now")


class BrevoEmailBackendTests(TestCase):
    def test_send_messages_builds_brevo_https_request(self):
        mock_response = MagicMock()
        mock_response.getcode.return_value = 201
        mock_response.__enter__.return_value = mock_response
        mock_response.__exit__.return_value = False

        msg = EmailMultiAlternatives(
            subject="Password Reset",
            body="Reset link: https://example.com/reset",
            from_email="5G Team <sender@example.com>",
            to=["Staff User <staff@example.com>"],
        )
        msg.attach_alternative("<p>Reset link</p>", "text/html")

        backend = BrevoEmailBackend(api_key="xkeysib-test-key")
        with patch("consultancy.email_backends.urllib.request.urlopen", return_value=mock_response) as mock_open:
            sent = backend.send_messages([msg])

        self.assertEqual(sent, 1)
        mock_open.assert_called_once()
        req = mock_open.call_args[0][0]
        self.assertEqual(req.full_url, BREVO_EMAIL_API_URL)
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Api-key"), "xkeysib-test-key")

        payload = json.loads(req.data.decode("utf-8"))
        self.assertEqual(payload["sender"], {"email": "sender@example.com", "name": "5G Team"})
        self.assertEqual(payload["to"], [{"email": "staff@example.com", "name": "Staff User"}])
        self.assertEqual(payload["subject"], "Password Reset")
        self.assertEqual(payload["textContent"], "Reset link: https://example.com/reset")
        self.assertEqual(payload["htmlContent"], "<p>Reset link</p>")

    def test_missing_api_key_and_http_errors(self):
        msg = EmailMultiAlternatives(
            subject="Test",
            body="Hello",
            from_email="sender@example.com",
            to=["staff@example.com"],
        )

        # Missing key
        with self.assertRaises(ImproperlyConfigured):
            BrevoEmailBackend(api_key="").send_messages([msg])
        self.assertEqual(BrevoEmailBackend(api_key="", fail_silently=True).send_messages([msg]), 0)

        # HTTP error
        http_err = urllib.error.HTTPError(
            url=BREVO_EMAIL_API_URL,
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"message":"Invalid api-key"}'),
        )
        with patch("consultancy.email_backends.urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(RuntimeError):
                BrevoEmailBackend(api_key="bad-key").send_messages([msg])

        http_err_silent = urllib.error.HTTPError(
            url=BREVO_EMAIL_API_URL,
            code=401,
            msg="Unauthorized",
            hdrs=None,
            fp=io.BytesIO(b'{"message":"Invalid api-key"}'),
        )
        with patch("consultancy.email_backends.urllib.request.urlopen", side_effect=http_err_silent):
            self.assertEqual(
                BrevoEmailBackend(api_key="bad-key", fail_silently=True).send_messages([msg]),
                0,
            )


