
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from rest_framework.exceptions import PermissionDenied, ValidationError

from ..models import (
    Company,
    CompanyMembership,
    CompanyDeletionRequest,
)


RECOVERY_PERIOD_DAYS = 30


@transaction.atomic
def request_company_deletion(*, company_id, user):
    """
    Schedule permanent company deletion after a 30-day recovery period.

    The company must already be archived.
    Only the company owner can request deletion.

    No database records or storage objects are deleted here.
    """

    # Lock the company to prevent concurrent deletion requests.
    try:
        company = Company.objects.select_for_update().get(
            pk=company_id
        )
    except Company.DoesNotExist:
        raise Company.DoesNotExist(
            f"Company with ID {company_id} does not exist."
        )

    # Verify ownership.
    is_owner = CompanyMembership.objects.filter(
        company=company,
        user=user,
        role=CompanyMembership.Role.OWNER,
    ).exists()

    if not is_owner:
        raise PermissionDenied(
            "Only the company owner can request permanent deletion."
        )

    # Deletion requires prior archiving.
    if not company.is_archived:
        raise ValidationError(
            "The company must be archived before permanent deletion."
        )

    # Prevent duplicate active deletion requests.
    active_request = CompanyDeletionRequest.objects.filter(
        company=company,
        status__in=[
            CompanyDeletionRequest.Status.SCHEDULED,
            CompanyDeletionRequest.Status.PROCESSING,
            CompanyDeletionRequest.Status.FAILED,
        ],
    ).first()

    if active_request:
        raise ValidationError(
            "A permanent deletion request already exists for this company."
        )

    requested_at = timezone.now()

    deletion_request = CompanyDeletionRequest.objects.create(
        company=company,
        company_id_snapshot=company.id,
        company_name_snapshot=company.name,
        requested_by=user,
        status=CompanyDeletionRequest.Status.SCHEDULED,
        scheduled_deletion_at=(
                requested_at + timedelta(days=RECOVERY_PERIOD_DAYS)
        ),
    )

    return deletion_request

@transaction.atomic
def cancel_company_deletion(*, company_id, user):
    """
    Cancel a scheduled permanent company deletion.

    Only the company owner can cancel the request.
    Cancellation is allowed before the scheduled deletion deadline.

    The company remains archived after cancellation.
    """

    # Lock the company to prevent concurrent operations.
    try:
        company = Company.objects.select_for_update().get(
            pk=company_id
        )
    except Company.DoesNotExist:
        raise Company.DoesNotExist(
            f"Company with ID {company_id} does not exist."
        )

    # Verify ownership.
    is_owner = CompanyMembership.objects.filter(
        company=company,
        user=user,
        role=CompanyMembership.Role.OWNER,
    ).exists()

    if not is_owner:
        raise PermissionDenied(
            "Only the company owner can cancel permanent deletion."
        )

    # Lock the scheduled deletion request.
    deletion_request = (
        CompanyDeletionRequest.objects.select_for_update()
        .filter(
            company=company,
            status=CompanyDeletionRequest.Status.SCHEDULED,
        )
        .order_by("-requested_at")
        .first()
    )

    if not deletion_request:
        raise ValidationError(
            "No scheduled deletion request exists for this company."
        )

    # Check whether the recovery deadline has passed.
    if timezone.now() >= deletion_request.scheduled_deletion_at:
        raise ValidationError(
            "The deletion recovery period has expired. "
            "The request can no longer be cancelled."
        )

    # Cancel the request.
    deletion_request.status = CompanyDeletionRequest.Status.CANCELLED
    deletion_request.cancelled_at = timezone.now()

    deletion_request.save(
        update_fields=[
            "status",
            "cancelled_at",
            "updated_at",
        ]
    )

    return deletion_request