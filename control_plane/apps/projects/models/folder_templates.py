import uuid

from django.conf import settings
from django.db import models


class ProjectFolderTemplate(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, null=True, blank=True, related_name="project_folder_templates")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_folder_templates")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(models.functions.Lower("name"), "company", condition=models.Q(company__isnull=False), name="unique_company_folder_template_name"),
            models.UniqueConstraint(models.functions.Lower("name"), condition=models.Q(company__isnull=True), name="unique_system_folder_template_name"),
        ]

    @property
    def is_system_template(self):
        return self.company_id is None

    def __str__(self):
        return self.name


class ProjectFolderTemplateItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    template = models.ForeignKey(ProjectFolderTemplate, on_delete=models.CASCADE, related_name="items")
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="children")
    name = models.CharField(max_length=255)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "name"]
        constraints = [
            models.UniqueConstraint(models.functions.Lower("name"), "template", condition=models.Q(parent__isnull=True), name="unique_template_root_folder_name"),
            models.UniqueConstraint(models.functions.Lower("name"), "template", "parent", condition=models.Q(parent__isnull=False), name="unique_template_nested_folder_name"),
        ]

    def __str__(self):
        return self.name
