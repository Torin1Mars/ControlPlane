from django.db import transaction

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from ..models import Project
from ..serializers import ProjectSerializer
from ...audit.services import get_client_ip, record_audit_event


class ProjectListCreateView(generics.ListCreateAPIView):

    serializer_class = ProjectSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user,
                workspace__company__is_archived=False,
            )
            .select_related(
                "workspace",
                "workspace__company",
                "created_by",
            )
            .distinct()
        )

    @transaction.atomic
    def perform_create(self, serializer):
        project = serializer.save(
            created_by=self.request.user
        )

        company = project.workspace.company

        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="project.created",
            description=f"Project '{project.name}' was created.",
            metadata={
                "project_id": str(project.id),
                "project_name": project.name,
                "workspace_id": str(project.workspace_id),
            },
            ip_address=get_client_ip(self.request),
        )


class ProjectDetailView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = ProjectSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user,
                workspace__company__is_archived=False,
            )
            .select_related(
                "workspace",
                "workspace__company",
                "created_by",
            )
            .distinct()
        )

    @transaction.atomic
    def perform_update(self, serializer):
        project = serializer.save()

        record_audit_event(
            actor=self.request.user,
            company=project.workspace.company,
            event_type="project.updated",
            description=f"Project '{project.name}' was updated.",
            metadata={
                "project_id": str(project.id),
                "project_name": project.name,
            },
            ip_address=get_client_ip(self.request),
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        project_id = str(instance.id)
        project_name = instance.name
        company = instance.workspace.company

        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="project.deleted",
            description=f"Project '{project_name}' was deleted.",
            metadata={
                "project_id": project_id,
                "project_name": project_name,
            },
            ip_address=get_client_ip(self.request),
        )

        instance.delete()
