from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views_manage, views_public
from .forms import StaffSetPasswordForm

urlpatterns = [
    # Public routes
    path("", views_public.home, name="home"),
    path("reviews/submit/", views_public.submit_review, name="submit_review"),
    path("enquiries/submit/", views_public.submit_enquiry, name="submit_enquiry"),
    path("jobs/", views_public.job_list, name="job_list"),
    path("jobs/<slug:slug>/", views_public.job_detail, name="job_detail"),
    # Custom staff admin panel (/manage/)
    path("manage/login/", views_manage.manage_login, name="manage_login"),
    path("manage/logout/", views_manage.manage_logout, name="manage_logout"),
    path(
        "manage/password-reset/",
        views_manage.StaffPasswordResetView.as_view(),
        name="manage_password_reset",
    ),
    path(
        "manage/password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="consultancy/manage/password_reset_done.html"
        ),
        name="manage_password_reset_done",
    ),
    path(
        "manage/password-reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="consultancy/manage/password_reset_confirm.html",
            form_class=StaffSetPasswordForm,
            success_url=reverse_lazy("manage_password_reset_complete"),
        ),
        name="manage_password_reset_confirm",
    ),
    path(
        "manage/password-reset/complete/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="consultancy/manage/password_reset_complete.html"
        ),
        name="manage_password_reset_complete",
    ),
    path("manage/", views_manage.dashboard, name="manage_dashboard"),
    path("manage/jobs/", views_manage.manage_jobs, name="manage_jobs"),
    path("manage/jobs/create/", views_manage.manage_job_create, name="manage_job_create"),
    path("manage/jobs/<int:pk>/edit/", views_manage.manage_job_edit, name="manage_job_edit"),
    path("manage/jobs/<int:pk>/toggle/", views_manage.manage_job_toggle, name="manage_job_toggle"),
    path("manage/jobs/<int:pk>/delete/", views_manage.manage_job_delete, name="manage_job_delete"),
    path("manage/stories/", views_manage.manage_stories, name="manage_stories"),
    path("manage/stories/create/", views_manage.manage_story_create, name="manage_story_create"),
    path("manage/stories/<int:pk>/edit/", views_manage.manage_story_edit, name="manage_story_edit"),
    path("manage/stories/<int:pk>/toggle/", views_manage.manage_story_toggle, name="manage_story_toggle"),
    path("manage/stories/<int:pk>/delete/", views_manage.manage_story_delete, name="manage_story_delete"),
    path("manage/reviews/", views_manage.manage_reviews, name="manage_reviews"),
    path("manage/reviews/<int:pk>/status/", views_manage.manage_review_status, name="manage_review_status"),
    path("manage/reviews/<int:pk>/delete/", views_manage.manage_review_delete, name="manage_review_delete"),
    path("manage/applications/", views_manage.manage_applications, name="manage_applications"),
    path(
        "manage/applications/<int:pk>/status/",
        views_manage.manage_application_status,
        name="manage_application_status",
    ),
    path("manage/enquiries/", views_manage.manage_enquiries, name="manage_enquiries"),
    path(
        "manage/enquiries/<int:pk>/status/",
        views_manage.manage_enquiry_status,
        name="manage_enquiry_status",
    ),
    path(
        "manage/resumes/application/<int:pk>/",
        views_manage.download_application_resume,
        name="download_application_resume",
    ),
    path(
        "manage/resumes/enquiry/<int:pk>/",
        views_manage.download_enquiry_resume,
        name="download_enquiry_resume",
    ),
    path("manage/settings/", views_manage.manage_settings, name="manage_settings"),
    path("manage/admins/", views_manage.manage_admins, name="manage_admins"),
    path("manage/admins/create/", views_manage.manage_admin_create, name="manage_admin_create"),
    path("manage/admins/<int:pk>/toggle/", views_manage.manage_admin_toggle, name="manage_admin_toggle"),
    path("manage/admins/<int:pk>/delete/", views_manage.manage_admin_delete, name="manage_admin_delete"),
]
