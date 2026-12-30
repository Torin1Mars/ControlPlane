
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Company, CompanyMembership
from .serializers import CompanySerializer
from ..audit.services import record_audit_event, get_client_ip
from ..workspaces.models import Workspace

from rest_framework.exceptions import NotFound

from .services.company_deletion import (
    request_company_deletion,
    cancel_company_deletion,
    RECOVERY_PERIOD_DAYS,
)

class CompanyListCreateView(generics.ListCreateAPIView):

    serializer_class = CompanySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Company.objects.filter(
            memberships__user=self.request.user,
            is_archived=False,
        ).distinct()

    @transaction.atomic
    def perform_create(self, serializer):
        # 1. Create the company
        company = serializer.save(
            created_by=self.request.user
        )

        # 2. Make the registering user the company owner
        CompanyMembership.objects.create(
            company=company,
            user=self.request.user,
            role=CompanyMembership.Role.OWNER,
        )

        # 3. Automatically create the company's workspace
        workspace = Workspace.objects.create(
            company=company,
            status=Workspace.Status.READY,
        )

        # 4. Record the company creation event
        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="company.created",
            description=f"Company '{company.name}' was created!",
            metadata={
                "company_id": company.id,
                "company_name": company.name,
                "workspace_id": str(workspace.id),
            },
            ip_address=get_client_ip(self.request),
        )


class CompanyArchiveView(APIView):

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, company_id):

        company = get_object_or_404(
            Company.objects.select_for_update(),
            id=company_id,
        )

        # Only company owners can archive a company
        is_owner = CompanyMembership.objects.filter(
            company=company,
            user=request.user,
            role=CompanyMembership.Role.OWNER,
        ).exists()

        if not is_owner:
            return Response(
                {"detail": "Only the company owner can archive this company."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Prevent archiving an already archived company
        if company.is_archived:
            return Response(
                {"detail": "This company is already archived."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        company.is_archived = True
        company.archived_at = timezone.now()
        company.archived_by = request.user

        company.save(
            update_fields=[
                "is_archived",
                "archived_at",
                "archived_by",
                "updated_at",
            ]
        )

        record_audit_event(
            actor=request.user,
            company=company,
            event_type="company.archived",
            description=f"Company '{company.name}' was archived.",
            metadata={
                "company_id": company.id,
                "company_name": company.name,
            },
            ip_address=get_client_ip(request),
        )

        return Response(
            {
                "detail": "Company archived successfully.",
                "company_id": company.id,
                "is_archived": company.is_archived,
                "archived_at": company.archived_at,
            },
            status=status.HTTP_200_OK,
        )


class CompanyDeletionRequestView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, company_id):

        try:
            deletion_request = request_company_deletion(
                company_id=company_id,
                user=request.user,
            )
        except Company.DoesNotExist:
            raise NotFound("Company not found.")

        # Record the deletion request in the audit log
        record_audit_event(
            actor=request.user,
            company=deletion_request.company,
            event_type="company.deletion_requested",
            description=(
                f"Permanent deletion requested for company "
                f"'{deletion_request.company_name_snapshot}'."
            ),
            metadata={
                "company_id": deletion_request.company_id_snapshot,
                "company_name": deletion_request.company_name_snapshot,
                "deletion_request_id": str(deletion_request.id),
                "scheduled_deletion_at": (
                    deletion_request.scheduled_deletion_at.isoformat()
                ),
                "recovery_period_days": RECOVERY_PERIOD_DAYS,
            },
            ip_address=get_client_ip(request),
        )

        return Response(
            {
                "detail": "Company deletion scheduled.",
                "deletion_request_id": str(deletion_request.id),
                "status": deletion_request.status,
                "scheduled_deletion_at": (
                    deletion_request.scheduled_deletion_at
                ),
                "recovery_period_days": RECOVERY_PERIOD_DAYS,
            },
            status=status.HTTP_201_CREATED,
        )


class CompanyDeletionCancelView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, company_id):

        try:
            deletion_request = cancel_company_deletion(
                company_id=company_id,
                user=request.user,
            )
        except Company.DoesNotExist:
            raise NotFound("Company not found.")

        record_audit_event(
            actor=request.user,
            company=deletion_request.company,
            event_type="company.deletion_cancelled",
            description=(
                f"Permanent deletion cancelled for company "
                f"'{deletion_request.company_name_snapshot}'."
            ),
            metadata={
                "company_id": deletion_request.company_id_snapshot,
                "company_name": deletion_request.company_name_snapshot,
                "deletion_request_id": str(deletion_request.id),
            },
            ip_address=get_client_ip(request),
        )

        return Response(
            {
                "detail": "Company deletion cancelled successfully.",
                "deletion_request_id": str(deletion_request.id),
                "status": deletion_request.status,
                "cancelled_at": deletion_request.cancelled_at,
                "company_remains_archived": True,
            },
            status=status.HTTP_200_OK,
        )
