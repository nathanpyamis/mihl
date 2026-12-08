"""Encryption at rest for sensitive data.

- Encrypted model fields store Fernet tokens (AES-128-CBC + HMAC-SHA256) in the database.
- EncryptedFileSystemStorage encrypts every uploaded file on disk.
- Keys come from settings.ENCRYPTION_KEYS. The first key encrypts; all keys can decrypt, so you can rotate keys.

Encrypted fields cannot be filtered, sorted or aggregated in SQL. Do that in Python.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from cryptography.fernet import Fernet, MultiFernet
from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models.query_utils import DeferredAttribute

_cipher = None


def _get_cipher():
    global _cipher
    if _cipher is None:
        _cipher = MultiFernet([Fernet(key) for key in settings.ENCRYPTION_KEYS])
    return _cipher


def encrypt_text(text):
    return _get_cipher().encrypt(text.encode("utf-8")).decode("ascii")


def decrypt_text(token):
    # An InvalidToken error here means the key is wrong or the data was altered. Never hide it.
    return _get_cipher().decrypt(token.encode("ascii")).decode("utf-8")


class _EncryptedMixin:
    def _encode(self, value):
        return str(value)

    def _decode(self, text):
        return text

    def get_prep_value(self, value):
        if value is None or value == "":
            return value
        return encrypt_text(self._encode(value))

    def from_db_value(self, value, expression, connection):
        if value is None or value == "":
            return value
        return self._decode(decrypt_text(value))


class EncryptedTextField(_EncryptedMixin, models.TextField):
    """Multi-line text, encrypted."""


class EncryptedCharField(EncryptedTextField):
    """Single-line text, encrypted."""

    def formfield(self, **kwargs):
        kwargs.setdefault("form_class", forms.CharField)
        return models.Field.formfield(self, **kwargs)


class EncryptedDateField(_EncryptedMixin, models.TextField):
    def _encode(self, value):
        return (value if isinstance(value, date) else date.fromisoformat(str(value))).isoformat()

    def _decode(self, text):
        return date.fromisoformat(text)

    def to_python(self, value):
        if value is None or isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            raise ValidationError("Enter a valid date.")

    def formfield(self, **kwargs):
        kwargs.setdefault("form_class", forms.DateField)
        return models.Field.formfield(self, **kwargs)


def _as_decimal(value):
    """Text typed into a form or admin box becomes a Decimal at once, so it can be compared and added up."""
    if value is None or isinstance(value, Decimal):
        return value
    if isinstance(value, str) and value.strip() == "":
        return None
    try:
        return Decimal(str(value).strip())
    except InvalidOperation:
        return value  # left as it is; field validation reports "Enter a valid amount."


class _DecimalAttribute(DeferredAttribute):
    """Whatever is assigned to an encrypted money field (a string from a form, an int) is stored as Decimal."""

    def __set__(self, instance, value):
        instance.__dict__[self.field.attname] = _as_decimal(value)


class EncryptedDecimalField(_EncryptedMixin, models.TextField):
    descriptor_class = _DecimalAttribute

    def _encode(self, value):
        return str(Decimal(str(value)))

    def _decode(self, text):
        return Decimal(text)

    def to_python(self, value):
        if value is None or value == "":
            return None
        try:
            return Decimal(str(value))
        except InvalidOperation:
            raise ValidationError("Enter a valid amount.")

    def formfield(self, **kwargs):
        kwargs.setdefault("form_class", forms.DecimalField)
        kwargs.setdefault("max_digits", 14)
        kwargs.setdefault("decimal_places", 2)
        return models.Field.formfield(self, **kwargs)


class EncryptedFileSystemStorage(FileSystemStorage):
    """Stores files as Fernet tokens and decrypts them when opened."""

    def _save(self, name, content):
        content.seek(0)
        return super()._save(name, ContentFile(_get_cipher().encrypt(content.read())))

    def _open(self, name, mode="rb"):
        with super()._open(name, "rb") as stored:
            data = _get_cipher().decrypt(stored.read())
        return ContentFile(data, name=name)
