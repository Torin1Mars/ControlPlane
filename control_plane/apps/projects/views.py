from django.shortcuts import render

# Create your views here.

import mimetypes
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.http import FileResponse

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Project, ProjectFolder, ProjectFile
from .serializers import (
    ProjectSerializer,
    ProjectFileSerializer,
    ProjectFolderSerializer,
)


from ..audit.services import (
    record_audit_event,
    get_client_ip,
)


from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.exceptions import ValidationError

from .models import ProjectFile
from .serializers import ProjectFileSerializer


class ProjectListCreateView(generics.ListCreateAPIView):

    serializer_class = ProjectSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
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
                workspace__company__memberships__user=self.request.user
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


class ProjectFolderListCreateView(generics.ListCreateAPIView):

    serializer_class = ProjectFolderSerializer
    permission_classes = [IsAuthenticated]

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
            ),
            pk=self.kwargs["project_id"],
        )

    def get_queryset(self):
        project = self.get_project()

        return (
            ProjectFolder.objects.filter(project=project)
            .select_related("project", "parent", "created_by")
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = self.get_project()
        return context

    @transaction.atomic
    def perform_create(self, serializer):
        project = self.get_project()

        folder = serializer.save(
            project=project,
            created_by=self.request.user,
        )

        record_audit_event(
            actor=self.request.user,
            company=project.workspace.company,
            event_type="project.folder.created",
            description=(
                f"Folder '{folder.name}' was created "
                f"in project '{project.name}'."
            ),
            metadata={
                "project_id": str(project.id),
                "folder_id": str(folder.id),
                "folder_name": folder.name,
                "parent_id": (
                    str(folder.parent_id) if folder.parent_id else None
                ),
            },
            ip_address=get_client_ip(self.request),
        )


class ProjectFileListCreateView(generics.ListCreateAPIView):

    serializer_class = ProjectFileSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
            ),
            pk=self.kwargs["project_id"],
        )

    def get_queryset(self):
        project = self.get_project()

        return (
            ProjectFile.objects.filter(
                project=project
            )
            .select_related("project", "uploaded_by")
        )

    @transaction.atomic
    def perform_create(self, serializer):
        project = self.get_project()

        uploaded_file = self.request.FILES.get("file")

        if not uploaded_file:
            raise ValidationError({
                "file": "A file is required."
            })

        serializer.save(
            project=project,
            uploaded_by=self.request.user,
            original_name=uploaded_file.name,
        )


class ProjectFileDownloadView(generics.GenericAPIView):

    permission_classes = [IsAuthenticated]

    def get(self, request, project_id, file_id):
        project_file = get_object_or_404(
            ProjectFile.objects.filter(
                project__workspace__company__memberships__user=request.user,
                project_id=project_id,
            ),
            pk=file_id,
        )

        # Open the file from Silo storage.
        file_handle = project_file.file.open("rb")

        # Determine the appropriate content type.
        content_type, _ = mimetypes.guess_type(
            project_file.original_name
        )

        return FileResponse(
            file_handle,
            as_attachment=True,
            filename=project_file.original_name,
            content_type=content_type or "application/octet-stream",
        )


class ProjectFileDeleteView(generics.GenericAPIView):

    permission_classes = [IsAuthenticated]

    def delete(self, request, project_id, file_id):

        project_file = get_object_or_404(
            ProjectFile.objects.filter(
                project__workspace__company__memberships__user=request.user,
                project_id=project_id,
            ),
            pk=file_id,
        )

        # Delete the actual object from Silo storage first.
        storage = project_file.file.storage
        storage_name = project_file.file.name

        storage.delete(storage_name)

        # Delete the database record only after storage deletion succeeds.
        project_file.delete()

        return Response(status=204)
