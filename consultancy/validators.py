import os
import re
import zipfile

from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}
ALLOWED_PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png"}

PDF_MAGIC = b"%PDF-"
DOC_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
ZIP_MAGIC = b"PK\x03\x04"


def _read_header(uploaded_file, length: int = 16) -> bytes:
    pos = uploaded_file.tell() if hasattr(uploaded_file, "tell") else 0
    uploaded_file.seek(0)
    data = uploaded_file.read(length)
    uploaded_file.seek(pos)
    return data


def validate_resume_file(uploaded_file) -> None:
    """Validate resume extension, size (<= 2 MB), and file signature."""
    if not uploaded_file:
        return

    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        raise ValidationError("Resume must be a PDF, DOC, or DOCX file.")

    max_bytes = getattr(settings, "MAX_RESUME_SIZE_BYTES", 2 * 1024 * 1024)
    if uploaded_file.size > max_bytes:
        raise ValidationError("Resume file size must not exceed 2 MB.")

    header = _read_header(uploaded_file, 16)
    if ext == ".pdf":
        if not header.startswith(PDF_MAGIC):
            raise ValidationError("Uploaded file is not a valid PDF document.")
    elif ext == ".doc":
        if not header.startswith(DOC_MAGIC):
            raise ValidationError("Uploaded file is not a valid DOC document.")
    elif ext == ".docx":
        if not header.startswith(ZIP_MAGIC):
            raise ValidationError("Uploaded file is not a valid DOCX document.")
        pos = uploaded_file.tell()
        uploaded_file.seek(0)
        try:
            with zipfile.ZipFile(uploaded_file) as archive:
                names = set(archive.namelist())
                if "[Content_Types].xml" not in names:
                    raise ValidationError("Uploaded file is not a valid DOCX document.")
        except zipfile.BadZipFile as exc:
            raise ValidationError("Uploaded file is not a valid DOCX document.") from exc
        finally:
            uploaded_file.seek(pos)


def validate_story_photo(uploaded_file) -> None:
    """Validate success story photo extension, size (<= 2 MB), and image integrity."""
    if not uploaded_file:
        return

    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in ALLOWED_PHOTO_EXTENSIONS:
        raise ValidationError("Photo must be a JPG or PNG image.")

    max_bytes = getattr(settings, "MAX_PHOTO_SIZE_BYTES", 2 * 1024 * 1024)
    if uploaded_file.size > max_bytes:
        raise ValidationError("Photo file size must not exceed 2 MB.")

    pos = uploaded_file.tell()
    uploaded_file.seek(0)
    try:
        img = Image.open(uploaded_file)
        img_format = (img.format or "").upper()
        img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError("Uploaded file is not a valid JPG or PNG image.") from exc
    finally:
        uploaded_file.seek(pos)

    if img_format not in {"JPEG", "PNG"}:
        raise ValidationError("Photo must be a valid JPG or PNG image.")


def validate_phone_number(value: str) -> str:
    """Ensure phone contains a reasonable number of digits and valid characters."""
    cleaned = (value or "").strip()
    if not re.fullmatch(r"[0-9+\-\s()]{7,30}", cleaned):
        raise ValidationError("Enter a valid phone number.")
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 7 or len(digits) > 15:
        raise ValidationError("Phone number must contain between 7 and 15 digits.")
    return cleaned
