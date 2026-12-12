from django.db import models

# Create your models here.
import uuid

from django.db import models
from apps.companies.models import Company


class Workspace(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROVISIONING = "provisioning", "Provisioning"
        READY = "ready", "Ready"
        SUSPENDED = "suspended", "Suspended"
        FAILED = "failed", "Failed"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    company = models.OneToOneField(
        Company,
        on_delete=models.PROTECT,
        related_name="workspace",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.READY,
    )

    endpoint_url = models.URLField(
        max_length=1000,
        blank=True,
        null=True,
    )

    provisioned_at = models.DateTimeField(
        blank=True,
        null=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.company.name}'s Workspace"