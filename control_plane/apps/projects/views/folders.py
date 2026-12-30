from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from ..models import Project, ProjectFolder
from ..serializers import ProjectFolderSerializer
from ...audit.services import get_client_ip, record_audit_event


class ProjectFolderListCreateView(generics.ListCreateAPIView):

    serializer_class = ProjectFolderSerializer
    permission_classes = [IsAuthenticated]

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user,
                workspace__company__is_archived=False
            ),
            pk=self.kwargs["project_id"],
        )

    def get_queryset(self):
        project = self.get_project()

        return (
            ProjectFolder.objects.filter(
                project=project,
                parent__isnull=True,
            )
            .select_related(
                "project",
                "parent",
                "created_by",
            )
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

    def list(self, request, *args, **kwargs):
        project = self.get_project()

        # Retrieve every folder belonging to this project in one query.
        folders = list(
            ProjectFolder.objects.filter(project=project)
            .select_related("created_by")
            .order_by("name")
        )

        # Organize folders by their parent ID.
        children_by_parent = {}

        for folder in folders:
            children_by_parent.setdefault(folder.parent_id, []).append(folder)

        # Only root folders are returned at the top level.
        root_folders = children_by_parent.get(None, [])

        serializer = self.get_serializer(
            root_folders,
            many=True,
            context={
                **self.get_serializer_context(),
                "folder_children": children_by_parent,
            },
        )
        return Response(serializer.data)


class ProjectFolderDetailView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = ProjectFolderSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["patch", "delete", "options", "head"]

    lookup_field = "pk"
    lookup_url_kwarg = "folder_id"

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user,
                workspace__company__is_archived=False,
            ),
            pk=self.kwargs["project_id"],
        )

    def get_queryset(self):
        project = self.get_project()

        return ProjectFolder.objects.filter(
            project=project
        ).select_related(
            "project",
            "parent",
            "created_by",
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = self.get_project()
        return context

    @transaction.atomic
    def perform_update(self, serializer):
        folder = serializer.save()

        record_audit_event(
            actor=self.request.user,
            company=folder.project.workspace.company,
            event_type="project.folder.updated",
            description=(
                f"Folder '{folder.name}' was updated "
                f"in project '{folder.project.name}'."
            ),
            metadata={
                "project_id": str(folder.project_id),
                "folder_id": str(folder.id),
                "folder_name": folder.name,
                "parent_id": (
                    str(folder.parent_id) if folder.parent_id else None
                ),
            },
            ip_address=get_client_ip(self.request),
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        folder_id = str(instance.id)
        folder_name = instance.name
        project = instance.project

        record_audit_event(
            actor=self.request.user,
            company=project.workspace.company,
            event_type="project.folder.deleted",
            description=f"Folder '{folder_name}' was deleted from project '{project.name}'.",
            metadata={
                "project_id": str(project.id),
                "folder_id": folder_id,
                "folder_name": folder_name,
                "parent_id": str(instance.parent_id) if instance.parent_id else None,
            },
            ip_address=get_client_ip(self.request),
        )

        instance.delete()
