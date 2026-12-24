import os
import uuid

from django.conf import settings
from django.db import models

from .project import Project
from .folders import ProjectFolder


def project_file_upload_path(instance, filename):
    """Store each project's files under a separate prefix with unique object names."""
    extension = os.path.splitext(filename)[1].lower()
    return f"projects/{instance.project_id}/files/{uuid.uuid4()}{extension}"


# Preserve the callable's historical import path used by existing migrations.
project_file_upload_path.__module__ = "apps.projects.models"


class ProjectFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="files")
    folder = models.ForeignKey(ProjectFolder, null=True, blank=True, on_delete=models.SET_NULL, related_name="files")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="uploaded_project_files")
    original_name = models.CharField(max_length=255)
    file = models.FileField(upload_to=project_file_upload_path)
    file_type = models.CharField(max_length=30, blank=True)
    file_size = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    metadata_record = models.OneToOneField(
        "metadata.MetadataRecord",
        on_delete=models.CASCADE,
        related_name="project_file",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.file and self.file.name:
            if not self.file_size:
                self.file_size = self.file.size
            if not self.file_type:
                self.file_type = os.path.splitext(self.original_name)[1].lower().lstrip(".")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.original_name} ({self.project.name})"
