from django.core.files.storage import storages
from django.db import transaction

from ..models import CompanyDeletionStorageObject
from ...projects.models.files import ProjectFile

from django.core.files.storage import storages
from django.db import transaction
from django.utils import timezone

DEFAULT_STORAGE_ALIAS = "default"


@transaction.atomic
def create_company_storage_inventory(*, deletion_request):
    """
    Create an inventory of all engineering files belonging to a company.

    This function only records storage references.
    It does not delete physical files or database records.

    Safe to retry: existing inventory entries are not duplicated.
    """

    company_id = deletion_request.company_id_snapshot

    # Resolve the configured Django storage backend.
    storage = storages[DEFAULT_STORAGE_ALIAS]
    bucket_name = getattr(storage, "bucket_name", None)

    if not bucket_name:
        raise RuntimeError(
            f"Storage backend '{DEFAULT_STORAGE_ALIAS}' "
            "does not expose a bucket_name."
        )

    # Retrieve all stored object keys belonging to this company.
    file_keys = (
        ProjectFile.objects
        .filter(project__workspace__company_id=company_id)
        .exclude(file="")
        .values_list("file", flat=True)
        .iterator()
    )

    created_count = 0
    existing_count = 0

    for object_key in file_keys:

        _, created = CompanyDeletionStorageObject.objects.get_or_create(
            deletion_request=deletion_request,
            storage_alias=DEFAULT_STORAGE_ALIAS,
            bucket_name=bucket_name,
            object_key=object_key,
        )

        if created:
            created_count += 1
        else:
            existing_count += 1

    return {
        "created_count": created_count,
        "existing_count": existing_count,
        "total_count": created_count + existing_count,
        "bucket_name": bucket_name,
    }

def delete_company_storage_object(*, storage_object_id):
    """
    Delete one inventoried storage object.

    Supports retries:
    - Pending objects can be deleted.
    - Failed objects can be retried.
    - Already deleted objects are skipped.

    The database inventory record is preserved.
    """

    with transaction.atomic():

        # Lock the inventory record to prevent concurrent cleanup.
        storage_object = (
            CompanyDeletionStorageObject.objects
            .select_for_update()
            .get(pk=storage_object_id)
        )

        # Do not repeat successfully completed operations.
        if storage_object.status == (
                CompanyDeletionStorageObject.Status.DELETED
        ):
            return {
                "status": "deleted",
                "already_deleted": True,
            }

        # Record this attempt.
        storage_object.attempt_count += 1
        storage_object.last_attempt_at = timezone.now()
        storage_object.last_error = ""

        try:
            # Resolve the configured storage backend.
            storage = storages[storage_object.storage_alias]

            # Safety check: never delete from a different bucket.
            configured_bucket = getattr(
                storage,
                "bucket_name",
                None,
            )

            if configured_bucket != storage_object.bucket_name:
                raise RuntimeError(
                    "Configured storage bucket does not match "
                    "the inventoried bucket."
                )

            # Delete the exact inventoried object.
            storage.delete(storage_object.object_key)

        except Exception as exc:

            storage_object.status = (
                CompanyDeletionStorageObject.Status.FAILED
            )
            storage_object.last_error = str(exc)

            storage_object.save(
                update_fields=[
                    "status",
                    "attempt_count",
                    "last_attempt_at",
                    "last_error",
                ]
            )

            return {
                "status": "failed",
                "error": str(exc),
                "attempt_count": storage_object.attempt_count,
            }

        # Mark successful deletion.
        storage_object.status = (
            CompanyDeletionStorageObject.Status.DELETED
        )
        storage_object.deleted_at = timezone.now()
        storage_object.last_error = ""

        storage_object.save(
            update_fields=[
                "status",
                "attempt_count",
                "last_attempt_at",
                "deleted_at",
                "last_error",
            ]
        )

        return {
            "status": "deleted",
            "already_deleted": False,
            "attempt_count": storage_object.attempt_count,
        }

def delete_company_storage_objects(*, deletion_request):
    """
    Delete all pending and failed storage objects for one request.

    Each object is processed independently.
    A failure on one object does not stop the remaining objects.
    """

    storage_objects = (
        CompanyDeletionStorageObject.objects
        .filter(
            deletion_request=deletion_request,
            status__in=[
                CompanyDeletionStorageObject.Status.PENDING,
                CompanyDeletionStorageObject.Status.FAILED,
            ],
        )
        .values_list("id", flat=True)
        .iterator()
    )

    results = {
        "total": 0,
        "deleted": 0,
        "failed": 0,
        "already_deleted": 0,
    }

    for storage_object_id in storage_objects:

        result = delete_company_storage_object(
            storage_object_id=storage_object_id,
        )

        results["total"] += 1

        if result["status"] == "deleted":
            if result.get("already_deleted"):
                results["already_deleted"] += 1
            else:
                results["deleted"] += 1

        elif result["status"] == "failed":
            results["failed"] += 1

    # Include objects successfully processed in previous runs.
    results["already_deleted"] += (
        CompanyDeletionStorageObject.objects
        .filter(
            deletion_request=deletion_request,
            status=CompanyDeletionStorageObject.Status.DELETED,
        )
        .count()
    )

    return results