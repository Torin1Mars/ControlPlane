from django.contrib import admin

from .models import (
    MetadataTemplate,
    MetadataField,
    MetadataRecord,
)

# Register your models here.

class MetadataFieldInline(admin.TabularInline):
    model = MetadataField
    extra = 1


@admin.register(MetadataTemplate)
class MetadataTemplateAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "company",
        "target_type",
        "is_active",
        "created_at",
    )

    list_filter = (
        "target_type",
        "is_active",
        "company",
    )

    search_fields = ("name", "description")

    inlines = [MetadataFieldInline]


@admin.register(MetadataField)
class MetadataFieldAdmin(admin.ModelAdmin):
    list_display = (
        "label",
        "key",
        "template",
        "field_type",
        "is_required",
        "is_active",
        "position",
    )

    list_filter = (
        "field_type",
        "is_required",
        "is_active",
    )

    search_fields = ("label", "key", "template__name")


@admin.register(MetadataRecord)
class MetadataRecordAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "template",
        "created_by",
        "updated_at",
    )

    list_filter = ("template",)
    search_fields = ("template__name",)
    readonly_fields = ("created_at", "updated_at")
