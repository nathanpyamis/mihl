from django.contrib.admin.widgets import AdminDateWidget, AdminTextInputWidget

from .crypto import EncryptedCharField, EncryptedDateField, EncryptedDecimalField


class EncryptedFieldsAdminMixin:
    """Gives encrypted fields the right admin widgets (they are stored as text, so Django would pick a textarea)."""

    formfield_overrides = {
        EncryptedCharField: {"widget": AdminTextInputWidget},
        EncryptedDateField: {"widget": AdminDateWidget},
        EncryptedDecimalField: {"widget": AdminTextInputWidget},
    }
