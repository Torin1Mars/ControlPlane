import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from .project import Project


class ProjectFolder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="folders")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="subfolders")
    name = models.CharField(max_length=255)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_project_folders")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), "project", condition=Q(parent__isnull=True), name="unique_root_folder_name_per_project"),
            models.UniqueConstraint(Lower("name"), "project", "parent", condition=Q(parent__isnull=False), name="unique_nested_folder_name_per_parent"),
        ]

    def clean(self):
        super().clean()
        if self.parent and self.project_id != self.parent.project_id:
            raise ValidationError({"parent": "Parent folder must belong to the same project."})
        if self.parent_id == self.id and self.id is not None:
            raise ValidationError({"parent": "A folder cannot be its own parent."})

    def __str__(self):
        return f"{self.name} ({self.project.name})"
