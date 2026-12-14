from django.contrib import admin

# Register your models here.

from django.contrib import admin

from .models import Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "workspace",
        "status",
        "created_by",
        "created_at",
    )

    list_filter = ("status", "created_at")
    search_fields = (
        "name",
        "description",
        "workspace__company__name",
        "created_by__email",
    )

    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )
