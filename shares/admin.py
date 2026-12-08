from django.contrib import admin

from accounts.admin_utils import EncryptedFieldsAdminMixin

from .models import ShareApplication


@admin.register(ShareApplication)
class ShareApplicationAdmin(EncryptedFieldsAdminMixin, admin.ModelAdmin):
    list_display = ("id", "full_name", "business_name", "kind", "number_of_shares", "status", "created_at")
    list_filter = ("kind", "status")
    search_fields = ("full_name", "business_name", "email")
