#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
pip install -r requirements-render.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input

if [[ -n "${DJANGO_SUPERUSER_USERNAME:-}" && -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]]; then
  python manage.py shell <<'EOF'
import os
from django.contrib.auth import get_user_model

User = get_user_model()
username = os.environ["DJANGO_SUPERUSER_USERNAME"].strip()
email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
password = os.environ["DJANGO_SUPERUSER_PASSWORD"]

if not username or not password:
    print("Skipping superuser sync: empty username or password.")
else:
    user, created = User.objects.get_or_create(
        username=username,
        defaults={
            "email": email,
            "is_staff": True,
            "is_superuser": True,
            "is_active": True,
        },
    )
    if email:
        user.email = email
    elif not user.email:
        print("WARNING: DJANGO_SUPERUSER_EMAIL is not set; password reset emails will not match this user.")
    user.is_staff = True
    user.is_superuser = True
    user.is_active = True
    user.set_password(password)
    user.save()

    action = "Created" if created else "Updated"
    print(f"{action} superuser '{username}'.")
EOF
fi
