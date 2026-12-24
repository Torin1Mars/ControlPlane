import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

# Create your models here.

class MetadataTemplate(models.Model):

    class TargetType(models.TextChoices):
        FILE = "file", "File"
        PART = "part", "Part"
        ASSEMBLY = "assembly", "Assembly"
        BOM_ITEM = "bom_item", "BOM Item"
        REVISION = "revision", "Revision"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="metadata_templates",
    )

    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)

    target_type = models.CharField(
        max_length=50,
        choices=TargetType.choices,
        default=TargetType.FILE,
    )

    file_extensions = models.JSONField(
        default=list,
        blank=True,
        help_text="Applicable extensions, without dots. Example: ['step', 'stp']",
    )

    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_metadata_templates",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="uniq_metadata_template_company_name",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(company__isnull=True),
                name="uniq_metadata_template_system_name",
            ),
        ]

    @property
    def is_system_template(self):
        return self.company_id is None

    def __str__(self):
        return self.name


class MetadataField(models.Model):

    class FieldType(models.TextChoices):
        TEXT = "text", "Text"
        LONG_TEXT = "long_text", "Long Text"
        INTEGER = "integer", "Integer"
        DECIMAL = "decimal", "Decimal"
        BOOLEAN = "boolean", "Boolean"
        DATE = "date", "Date"
        CHOICE = "choice", "Choice"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    template = models.ForeignKey(
        MetadataTemplate,
        on_delete=models.CASCADE,
        related_name="fields",
    )

    key = models.SlugField(max_length=100)

    label = models.CharField(max_length=150)

    field_type = models.CharField(
        max_length=30,
        choices=FieldType.choices,
        default=FieldType.TEXT,
    )

    is_required = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    position = models.PositiveIntegerField(default=0)

    help_text = models.TextField(blank=True)

    options = models.JSONField(
        default=list,
        blank=True,
        help_text="Available choices for choice fields.",
    )

    unit = models.CharField(
        max_length=30,
        blank=True,
        help_text="Example: mm, kg, MPa.",
    )

    class Meta:
        ordering = ["position", "label"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "key"],
                name="uniq_metadata_field_template_key",
            ),
        ]

    def __str__(self):
        return f"{self.template.name}: {self.label}"


class MetadataRecord(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    template = models.ForeignKey(
        MetadataTemplate,
        on_delete=models.PROTECT,
        related_name="records",
    )

    values = models.JSONField(
        default=dict,
        blank=True,
        help_text="User-entered metadata values.",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_metadata_records",
    )

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_metadata_records",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Metadata record: {self.template.name}"
