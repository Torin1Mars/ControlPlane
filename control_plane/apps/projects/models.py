import os

from django.db import models

# Create your models here.


import uuid

from django.conf import settings
from django.db import models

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

    description = models.TextField(
        blank=True,
    )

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
