from django.contrib import admin

from .models import Department, JobApplication, Vacancy


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(Vacancy)
class VacancyAdmin(admin.ModelAdmin):
    list_display = ("title", "department", "audience", "status", "closes_on", "posted_by")
    list_filter = ("status", "audience", "department", "level")
    search_fields = ("title", "location")


@admin.register(JobApplication)
class JobApplicationAdmin(admin.ModelAdmin):
    list_display = ("member", "vacancy", "stage", "created_at")
    list_filter = ("stage", "vacancy")
    readonly_fields = ("vacancy", "member", "cover_note", "created_at")
