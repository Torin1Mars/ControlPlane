from django.db.models import Q
from django.shortcuts import render

# Create your views here.

import mimetypes
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.http import FileResponse

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import (
    Project,
    ProjectFolder,
    ProjectFile,
    ProjectFolderTemplate,
    ProjectFolderTemplateItem,
)

from .serializers import (
    ProjectSerializer,
    ProjectFileSerializer,
    ProjectFolderSerializer,
    ProjectFolderTemplateSerializer,
    ProjectFolderTemplateItemSerializer,
)


from ..audit.services import (
    record_audit_event,
    get_client_ip,
)


from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.exceptions import ValidationError

from .models import ProjectFile
from .serializers import ProjectFileSerializer
from ..companies.models import CompanyMembership, Company


# ==========================================
# Folder template helper functions
# ==========================================

def can_manage_company_templates(user, company_id):
    return CompanyMembership.objects.filter(
        company_id=company_id,
        user=user,
        role__in=["owner", "admin"],
    ).exists()


def get_accessible_templates(user):
    return ProjectFolderTemplate.objects.filter(
        Q(company__isnull=True)
        | Q(company__memberships__user=user)
    ).distinct()


# ==========================================
# Existing project views
# ==========================================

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

class ProjectFolderDetailView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = ProjectFolderSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["patch", "delete", "options", "head"]

    lookup_field = "pk"
    lookup_url_kwarg = "folder_id"

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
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

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = self.get_project()
        return context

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


class ProjectFileDetailView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = ProjectFileSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["patch", "delete", "options", "head"]

    lookup_field = "pk"
    lookup_url_kwarg = "file_id"

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
            ),
            pk=self.kwargs["project_id"],
        )

    def get_queryset(self):
        project = self.get_project()

        return ProjectFile.objects.filter(
            project=project
        ).select_related(
            "project",
            "folder",
            "uploaded_by",
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = self.get_project()
        return context

    @transaction.atomic
    def perform_destroy(self, instance):

        storage = instance.file.storage
        storage_name = instance.file.name

        # Delete the physical file from Silo.
        storage.delete(storage_name)

        # Delete the database record.
        instance.delete()

    @transaction.atomic
    def perform_update(self, serializer):

        project_file = serializer.instance

        old_folder_id = (
            str(project_file.folder_id)
            if project_file.folder_id
            else None
        )

        updated_file = serializer.save()

        new_folder_id = (
            str(updated_file.folder_id)
            if updated_file.folder_id
            else None
        )

        # Only record a movement event when the folder actually changes.
        if old_folder_id != new_folder_id:
            record_audit_event(
                actor=self.request.user,
                company=updated_file.project.workspace.company,
                event_type="project.file.moved",
                description=(
                    f"File '{updated_file.original_name}' "
                    f"was moved to another folder."
                ),
                metadata={
                    "project_id": str(updated_file.project_id),
                    "file_id": str(updated_file.id),
                    "file_name": updated_file.original_name,
                    "old_folder_id": old_folder_id,
                    "new_folder_id": new_folder_id,
                },
                ip_address=get_client_ip(self.request),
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


class ProjectFolderTemplateListCreateView(generics.ListCreateAPIView):

    serializer_class = ProjectFolderTemplateSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_accessible_templates(
            self.request.user
        ).select_related(
            "company",
            "created_by",
        )

    def perform_create(self, serializer):
        company_id = self.request.data.get("company")

        if not company_id:
            raise ValidationError({
                "company": "Company ID is required."
            })

        if not can_manage_company_templates(
                self.request.user,
                company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can create templates."
            )

        company = get_object_or_404(
            Company,
            pk=company_id,
        )

        serializer.save(
            company=company,
            created_by=self.request.user,
        )


class ProjectFolderTemplateDetailView(
    generics.RetrieveUpdateDestroyAPIView
):

    serializer_class = ProjectFolderTemplateSerializer
    permission_classes = [IsAuthenticated]

    lookup_url_kwarg = "template_id"

    def get_queryset(self):
        return get_accessible_templates(
            self.request.user
        ).select_related(
            "company",
            "created_by",
        )

    def check_template_management_permission(self):
        if not can_manage_company_templates(
                self.request.user,
                self.get_object().company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can manage this template."
            )

    def perform_update(self, serializer):
        self.check_template_management_permission()
        serializer.save()

    def perform_destroy(self, instance):
        if not can_manage_company_templates(
                self.request.user,
                instance.company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can delete this template."
            )
        instance.delete()


class ProjectFolderTemplateItemListCreateView(
    generics.ListCreateAPIView
):

    serializer_class = ProjectFolderTemplateItemSerializer
    permission_classes = [IsAuthenticated]

    def get_template(self):
        return get_object_or_404(
            get_accessible_templates(self.request.user),
            pk=self.kwargs["template_id"],
        )

    def get_queryset(self):
        template = self.get_template()

        # Return root folders; children are serialized recursively.
        return template.items.filter(
            parent__isnull=True
        ).prefetch_related("children")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["template"] = self.get_template()
        return context

    def perform_create(self, serializer):
        template = self.get_template()

        if not can_manage_company_templates(
                self.request.user,
                template.company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can manage template folders."
            )

        serializer.save(template=template)


class ProjectFolderTemplateItemDetailView(
    generics.RetrieveUpdateDestroyAPIView
):

    serializer_class = ProjectFolderTemplateItemSerializer
    permission_classes = [IsAuthenticated]

    lookup_url_kwarg = "item_id"

    def get_template(self):
        return get_object_or_404(
            get_accessible_templates(self.request.user),
            pk=self.kwargs["template_id"],
        )

    def get_queryset(self):
        return self.get_template().items.select_related(
            "template",
            "parent",
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["template"] = self.get_template()
        return context

    def check_management_permission(self):
        template = self.get_template()

        if not can_manage_company_templates(
                self.request.user,
                template.company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can manage template folders."
            )

    def perform_update(self, serializer):
        self.check_management_permission()
        serializer.save()

    def perform_destroy(self, instance):
        self.check_management_permission()
        instance.delete()