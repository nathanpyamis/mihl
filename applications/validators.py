from django.conf import settings
from django.core.exceptions import ValidationError


def validate_pdf(upload):
    """Accept only genuine PDFs under the size limit (checks the file header, not just the name)."""
    limit_mb = settings.MAX_UPLOAD_MB
    if upload.size > limit_mb * 1024 * 1024:
        raise ValidationError(f"This file is too large. The limit is {limit_mb} MB.")
    if not upload.name.lower().endswith(".pdf"):
        raise ValidationError("Upload a PDF file (.pdf).")
    upload.seek(0)
    header = upload.read(5)
    upload.seek(0)
    if header != b"%PDF-":
        raise ValidationError("This file is not a valid PDF.")
