import uuid

from django.db import models

# Create your models here.
from django.conf import settings
from django.db import models


class Company(models.Model):
    name = models.CharField(max_length=255)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_companies",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    is_archived = models.BooleanField(default=False)

    archived_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="archived_companies",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["created_by", "name"],
                name="unique_company_name_per_user",
            ),
        ]

    def __str__(self):
        return self.name

class CompanyMembership(models.Model):

    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Administrator"
        MEMBER = "member", "Member"

    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        related_name="memberships",
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="company_memberships",
    )

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.MEMBER,
    )

    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["company", "user"],
                name="unique_company_membership",
            )
        ]

    def __str__(self):
        return f"{self.user} — {self.company} ({self.role})"



class CompanyDeletionRequest(models.Model):

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        FAILED = "failed", "Failed"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    # Nullable so the request survives permanent company deletion.
    company = models.ForeignKey(
        Company,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deletion_requests",
    )

    # Preserve the original company identity independently.
    company_id_snapshot = models.PositiveBigIntegerField()
    company_name_snapshot = models.CharField(max_length=255)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="company_deletion_requests",
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
    )

    requested_at = models.DateTimeField(auto_now_add=True)
    scheduled_deletion_at = models.DateTimeField()

    started_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    completed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    cancelled_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    last_error = models.TextField(blank=True, default="")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [
            models.Index(
                fields=["status", "scheduled_deletion_at"],
                name="company_del_status_due_idx",
            ),
        ]

    def __str__(self):
        return (
            f"Deletion request for {self.company_name_snapshot} "
            f"({self.status})"
        )


class CompanyDeletionStorageObject(models.Model):

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DELETED = "deleted", "Deleted"
        FAILED = "failed", "Failed"

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    deletion_request = models.ForeignKey(
        CompanyDeletionRequest,
        on_delete=models.CASCADE,
        related_name="storage_objects",
    )

    # Storage backend identification.
    storage_alias = models.CharField(
        max_length=100,
        default="default",
    )

    bucket_name = models.CharField(max_length=255)
    object_key = models.CharField(max_length=1024)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    attempt_count = models.PositiveIntegerField(default=0)

    last_attempt_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    deleted_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    last_error = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "deletion_request",
                    "storage_alias",
                    "bucket_name",
                    "object_key",
                ],
                name="uniq_del_req_storage_obj",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status"],
                name="company_del_obj_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.bucket_name}/{self.object_key} ({self.status})"
