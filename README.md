# 5G RECRUITMENT AGENCY — Job Consultancy Website

A responsive job consultancy web application built with **Django 5.2 LTS**, **MySQL**, and plain HTML, CSS, and JavaScript.

## Features

- **Public Website (`/`, `/jobs/`, `/jobs/<slug>/`)**
  - Services overview for job seekers (*No security deposit*) and employers (*permanent, contract, bulk hiring*).
  - Searchable & filterable open jobs board (keyword, location, industry category) with job detail pages and resume upload.
  - How It Works (*Register, Match, Interview, Join*) and 6 core industry verticals.
  - Success stories cards and moderated visitor reviews (emails are never displayed publicly).
  - General enquiry form for job seekers and employers with optional resume upload.
  - Footer and floating quick-connect buttons for WhatsApp Channel, Instagram, LinkedIn, and Email (all opening in a new tab).
- **Custom Staff Panel (`/manage/`)**
  - Separate staff-only portal (`/manage/login/`) with dashboard counts for jobs, applications, enquiries, and pending reviews.
  - Full CRUD + open/close for Jobs, publish/hide + JPG/PNG photo upload for Success Stories, approve/reject/delete for Reviews, status updates + search/filter + staff-only resume downloads for Applications and Enquiries, and editable Site Settings.
- **Security**
  - Server-side validation, CSRF protection, honeypot + signed timing token + IP rate-limiting on public forms.
  - Resumes validated for PDF/DOC/DOCX (extension, magic bytes, <= 2 MB) and stored outside `MEDIA_ROOT` so only authenticated staff can download them.
  - Success story photos validated for JPG/PNG (extension, Pillow verification, <= 2 MB).
  - Secrets (`SECRET_KEY`, `DB_PASSWORD`) stored in `.env`.

---

## Windows Setup Steps

### 1. Prerequisites
- Python 3.10–3.14 (tested on Python 3.14.6)
- MySQL Server 8.0+ running locally (`C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe`)

### 2. Create Virtual Environment & Install Dependencies
Open PowerShell in the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Create the MySQL Database & User
Connect to MySQL as `root`:

```powershell
& "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -u root -p
```

Run the following SQL statements (replace `'your-strong-password'` with a secure password):

```sql
CREATE DATABASE consultancy_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'consultancy_user'@'localhost' IDENTIFIED BY 'your-strong-password';
CREATE USER 'consultancy_user'@'127.0.0.1' IDENTIFIED BY 'your-strong-password';
GRANT ALL PRIVILEGES ON consultancy_db.* TO 'consultancy_user'@'localhost';
GRANT ALL PRIVILEGES ON consultancy_db.* TO 'consultancy_user'@'127.0.0.1';
-- Optional: grant test database permissions if running Django's test runner with this user
GRANT ALL PRIVILEGES ON test_consultancy_db.* TO 'consultancy_user'@'localhost';
GRANT ALL PRIVILEGES ON test_consultancy_db.* TO 'consultancy_user'@'127.0.0.1';
FLUSH PRIVILEGES;
EXIT;
```

### 4. Configure `.env`
Copy `.env.example` to `.env` and fill in your `SECRET_KEY` and MySQL credentials:

```powershell
Copy-Item .env.example .env
```

Generate a strong Django `SECRET_KEY`:

```powershell
.\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### 5. Run Migrations & Create a Staff Admin User

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
```

### 6. Run the Development Server & Tests

```powershell
# Run automated tests
.\.venv\Scripts\python.exe manage.py test

# Start local server
.\.venv\Scripts\python.exe manage.py runserver
```

- Public website: `http://127.0.0.1:8000/`
- Staff management panel: `http://127.0.0.1:8000/manage/`
