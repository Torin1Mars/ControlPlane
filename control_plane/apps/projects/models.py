
import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from ..workspaces.models import Workspace


class Project(models.Model):

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.PROTECT,
        related_name="projects",
    )

    name = models.CharField(max_length=255)

    description = models.TextField(blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_projects",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                name="unique_project_name_per_workspace",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.workspace.company.name})"


class ProjectFolder(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="folders",
    )

    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="subfolders",
    )

    name = models.CharField(max_length=255)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_project_folders",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "project",
                condition=Q(parent__isnull=True),
                name="unique_root_folder_name_per_project",
            ),
            models.UniqueConstraint(
                Lower("name"),
                "project",
                "parent",
                condition=Q(parent__isnull=False),
                name="unique_nested_folder_name_per_parent",
            ),
        ]

    def clean(self):
        super().clean()

        if self.parent and self.project_id != self.parent.project_id:
            raise ValidationError(
                {"parent": "Parent folder must belong to the same project."}
            )

        if self.parent_id == self.id and self.id is not None:
            raise ValidationError(
                {"parent": "A folder cannot be its own parent."}
            )

    def __str__(self):
        return f"{self.name} ({self.project.name})"


def project_file_upload_path(instance, filename):
    """
    Store files in a separate directory for each project.
    Generate unique storage names to avoid filename collisions.
    """
    extension = os.path.splitext(filename)[1].lower()

    return (
        f"projects/{instance.project_id}/files/"
        f"{uuid.uuid4()}{extension}"
    )


class ProjectFile(models.Model):

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="files",
    )

    folder = models.ForeignKey(
        ProjectFolder,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="files",
    )

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_project_files",
    )

    original_name = models.CharField(max_length=255)

    file = models.FileField(
        upload_to=project_file_upload_path,
    )

    file_type = models.CharField(
        max_length=30,
        blank=True,
    )

    file_size = models.PositiveBigIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.file and self.file.name:
            if not self.file_size:
                self.file_size = self.file.size

            if not self.file_type:
                self.file_type = (
                    os.path.splitext(self.original_name)[1]
                    .lower()
                    .lstrip(".")
                )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.original_name} ({self.project.name})"


class ProjectFolderTemplate(models.Model):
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
        related_name="project_folder_templates",
    )

    name = models.CharField(max_length=255)

    description = models.TextField(
        blank=True,
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_folder_templates",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

        constraints = [
            # Company templates: unique name within each company.
            models.UniqueConstraint(
                models.functions.Lower("name"),
                "company",
                condition=models.Q(company__isnull=False),
                name="unique_company_folder_template_name",
            ),

            # System templates: unique name across all system templates.
            models.UniqueConstraint(
                models.functions.Lower("name"),
                condition=models.Q(company__isnull=True),
                name="unique_system_folder_template_name",
            ),
        ]

    @property
    def is_system_template(self):
        return self.company_id is None

    def __str__(self):
        return self.name


class ProjectFolderTemplateItem(models.Model):
    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    template = models.ForeignKey(
        ProjectFolderTemplate,
        on_delete=models.CASCADE,
        related_name="items",
    )

    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
    )

    name = models.CharField(max_length=255)

    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "name"]

        constraints = [
            models.UniqueConstraint(
                models.functions.Lower("name"),
                "template",
                condition=models.Q(parent__isnull=True),
                name="unique_template_root_folder_name",
            ),
            models.UniqueConstraint(
                models.functions.Lower("name"),
                "template",
                "parent",
                condition=models.Q(parent__isnull=False),
                name="unique_template_nested_folder_name",
            ),
        ]

    def __str__(self):
        return self.name