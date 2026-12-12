from django.db import transaction
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import Company, CompanyMembership
from .serializers import CompanySerializer
from ..audit.services import record_audit_event, get_client_ip
from ..workspaces.models import Workspace


# Create your views here.


class CompanyListCreateView(generics.ListCreateAPIView):

    serializer_class = CompanySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Company.objects.filter(
            memberships__user=self.request.user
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
