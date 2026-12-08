from django.contrib import admin

from accounts.admin_utils import EncryptedFieldsAdminMixin

from .models import Application, Category, Document, Review


class DocumentInline(admin.TabularInline):
    model = Document
    extra = 0
    readonly_fields = ("original_name", "uploaded_at")


class ReviewInline(admin.TabularInline):
    model = Review
    extra = 0
    readonly_fields = ("reviewer", "round", "decision", "comment", "message_to_applicant", "created_at")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Application)
class ApplicationAdmin(EncryptedFieldsAdminMixin, admin.ModelAdmin):
    list_display = ("full_name", "application_type", "status", "round", "updated_at")
    list_filter = ("application_type", "status", "categories")
    search_fields = ("full_name", "applicant__email")
    inlines = [DocumentInline, ReviewInline]


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "sort_order")
    prepopulated_fields = {"slug": ("name",)}
