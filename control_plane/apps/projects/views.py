import os
import uuid
from django.db.models import Q



import mimetypes
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.http import FileResponse

from rest_framework import generics, serializers
from rest_framework.views import APIView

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
    ProjectFileBulkMoveSerializer,
    ProjectFileBulkDeleteSerializer,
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

# Create your views here.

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

    def get_folder_scope(self, project, folder_id):
        """
        Return IDs of the selected folder and all its descendants.
        If folder_id is None, return None (the entire project).
        """

        if folder_id is None or folder_id == "root":
            return None

        try:
            folder_id = uuid.UUID(folder_id)
        except (ValueError, TypeError, AttributeError):
            raise ValidationError({
                "folder": "Invalid folder ID."
            })

        folders = list(
            ProjectFolder.objects.filter(
                project=project
            ).values("id", "parent_id")
        )

        folder_map = {
            folder["id"]: folder["parent_id"]
            for folder in folders
        }

        if folder_id not in folder_map:
            raise ValidationError({
                "folder": "Folder does not exist in this project."
            })

        children_by_parent = {}

        for folder in folders:
            children_by_parent.setdefault(
                folder["parent_id"], []
            ).append(folder["id"])

        folder_ids = {folder_id}
        pending = [folder_id]

        while pending:
            current_id = pending.pop()

            children = children_by_parent.get(current_id, [])

            for child_id in children:
                if child_id not in folder_ids:
                    folder_ids.add(child_id)
                    pending.append(child_id)

        return folder_ids

    def get_queryset(self):
        project = self.get_project()

        queryset = ProjectFile.objects.filter(
            project=project
        ).select_related(
            "project",
            "folder",
            "uploaded_by",
        )

        folder_id = self.request.query_params.get("folder")
        search = self.request.query_params.get("search", "").strip()

        # Preserve existing behavior when search is not requested.
        if not search:
            if folder_id == "root":
                queryset = queryset.filter(folder__isnull=True)

            elif folder_id:
                queryset = queryset.filter(folder_id=folder_id)

            return queryset

        # Search mode: resolve the selected folder and its descendants.
        folder_ids = self.get_folder_scope(project, folder_id)

        if folder_ids is not None:
            queryset = queryset.filter(folder_id__in=folder_ids)

        return queryset.filter(
            original_name__icontains=search
        )

    def list(self, request, *args, **kwargs):
        search = request.query_params.get("search", "").strip()

        # Preserve the existing response format when search is absent.
        if not search:
            return super().list(request, *args, **kwargs)

        project = self.get_project()
        folder_id = request.query_params.get("folder")

        folder_ids = self.get_folder_scope(project, folder_id)

        # Search files.
        files = self.get_queryset()

        file_data = self.get_serializer(
            files,
            many=True,
        ).data

        search_terms = [search]

        # Support common singular/plural variations ending in "y" and "ies".
        if search.lower().endswith("y") and len(search) > 1:
            search_terms.append(search[:-1] + "ies")

        elif search.lower().endswith("ies") and len(search) > 3:
            search_terms.append(search[:-3] + "y")

        folder_search_query = Q()

        for term in search_terms:
            folder_search_query |= Q(name__icontains=term)

        folders = ProjectFolder.objects.filter(
            project=project,
        ).filter(folder_search_query)


        if folder_ids is not None:
            folders = folders.filter(id__in=folder_ids)

        folder_data = [
            {
                "id": str(folder.id),
                "name": folder.name,
                "parent_id": (
                    str(folder.parent_id)
                    if folder.parent_id else None
                ),
            }
            for folder in folders.order_by("name")
        ]

        return Response({
            "files": file_data,
            "folders": folder_data,
        })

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


class ProjectFileBulkMoveView(APIView):

    permission_classes = [IsAuthenticated]

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
            ),
            pk=self.kwargs["project_id"],
        )

    @transaction.atomic
    def post(self, request, project_id):

        project = self.get_project()

        # Validate request data.
        serializer = ProjectFileBulkMoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file_ids = serializer.validated_data["file_ids"]
        folder_id = serializer.validated_data["folder"]

        # Retrieve selected files belonging to this project only.
        files = ProjectFile.objects.filter(
            project=project,
            id__in=file_ids,
        )

        # Reject the entire operation if even one file is inaccessible.
        if files.count() != len(file_ids):
            raise ValidationError({
                "file_ids": (
                    "One or more files do not exist in this project."
                )
            })

        # Validate destination folder.
        destination_folder = None

        if folder_id is not None:
            destination_folder = ProjectFolder.objects.filter(
                project=project,
                id=folder_id,
            ).first()

            if destination_folder is None:
                raise ValidationError({
                    "folder": "Destination folder does not exist in this project."
                })

        # Identify files that actually need to move.
        if destination_folder is None:
            files_to_move = files.exclude(folder__isnull=True)
        else:
            files_to_move = files.exclude(
                folder_id=destination_folder.id
            )

        moved_file_ids = list(
            files_to_move.values_list("id", flat=True)
        )

        # Update database references only.
        # The physical Silo objects are not touched.
        moved_count = files_to_move.update(
            folder=destination_folder
        )

        # Record one audit event for the bulk operation.
        if moved_count:
            record_audit_event(
                actor=request.user,
                company=project.workspace.company,
                event_type="project.files.bulk_moved",
                description=(
                    f"{moved_count} files were moved "
                    f"in project '{project.name}'."
                ),
                metadata={
                    "project_id": str(project.id),
                    "file_ids": [
                        str(file_id) for file_id in moved_file_ids
                    ],
                    "moved_count": moved_count,
                    "destination_folder_id": (
                        str(destination_folder.id)
                        if destination_folder else None
                    ),
                },
                ip_address=get_client_ip(request),
            )

        return Response({
            "moved_count": moved_count,
            "file_ids": [
                str(file_id) for file_id in moved_file_ids
            ],
        })


class ProjectFileBulkDeleteView(APIView):
    permission_classes = [IsAuthenticated]

    def get_project(self):
        return get_object_or_404(
            Project.objects.filter(
                workspace__company__memberships__user=self.request.user
            ),
            pk=self.kwargs["project_id"],
        )

    @transaction.atomic
    def post(self, request, project_id):
        project = self.get_project()

        # Validate request data.
        serializer = ProjectFileBulkDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file_ids = serializer.validated_data["file_ids"]

        # Retrieve only files belonging to this project.
        files = list(
            ProjectFile.objects.filter(
                project=project,
                id__in=file_ids,
            )
        )

        # Reject the entire operation if any file is inaccessible.
        if len(files) != len(file_ids):
            raise ValidationError({
                "file_ids": (
                    "One or more files do not exist in this project."
                )
            })

        deleted_file_ids = [str(file.id) for file in files]

        # Delete physical objects from Silo.
        for file_record in files:
            file_record.file.storage.delete(file_record.file.name)

        # Delete database records after storage deletion succeeds.
        ProjectFile.objects.filter(
            project=project,
            id__in=file_ids,
        ).delete()

        # Record one audit event for the entire operation.
        record_audit_event(
            actor=request.user,
            company=project.workspace.company,
            event_type="project.files.bulk_deleted",
            description=(
                f"{len(files)} files were deleted "
                f"from project '{project.name}'."
            ),
            metadata={
                "project_id": str(project.id),
                "file_ids": deleted_file_ids,
                "deleted_count": len(files),
            },
            ip_address=get_client_ip(request),
        )

        return Response({
            "deleted_count": len(files),
            "file_ids": deleted_file_ids,
        })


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

        old_name = project_file.original_name

        old_folder_id = (
            str(project_file.folder_id)
            if project_file.folder_id
            else None
        )

        updated_file = serializer.save()

        new_name = updated_file.original_name

        # Update file_type if the filename or extension changed.
        if old_name != new_name:
            updated_file.file_type = (
                os.path.splitext(new_name)[1]
                .lower()
                .lstrip(".")
            )

            updated_file.save(update_fields=["file_type"])

        new_folder_id = (
            str(updated_file.folder_id)
            if updated_file.folder_id
            else None
        )

        # Record file renaming.
        if old_name != new_name:
            record_audit_event(
                actor=self.request.user,
                company=updated_file.project.workspace.company,
                event_type="project.file.renamed",
                description=(
                    f"File '{old_name}' was renamed to '{new_name}'."
                ),
                metadata={
                    "project_id": str(updated_file.project_id),
                    "file_id": str(updated_file.id),
                    "old_name": old_name,
                    "new_name": new_name,
                },
                ip_address=get_client_ip(self.request),
            )

        # Record file movement.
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

    @transaction.atomic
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

        template = serializer.save(
            company=company,
            created_by=self.request.user,
        )

        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="project.folder_template.created",
            description=(
                f"Folder template '{template.name}' was created."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "description": template.description,
            },
            ip_address=get_client_ip(self.request),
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
        template = self.get_object()

        if not can_manage_company_templates(
                self.request.user,
                template.company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can manage this template."
            )

        return template

    @transaction.atomic
    def perform_update(self, serializer):
        template = self.check_template_management_permission()

        old_name = template.name
        old_description = template.description

        template = serializer.save()

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.updated",
            description=(
                f"Folder template '{template.name}' was updated."
            ),
            metadata={
                "template_id": str(template.id),
                "old_name": old_name,
                "new_name": template.name,
                "old_description": old_description,
                "new_description": template.description,
            },
            ip_address=get_client_ip(self.request),
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        if not can_manage_company_templates(
                self.request.user,
                instance.company_id,
        ):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(
                "Only company owners and admins can delete this template."
            )

        template_id = str(instance.id)
        template_name = instance.name
        company = instance.company

        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="project.folder_template.deleted",
            description=(
                f"Folder template '{template_name}' was deleted."
            ),
            metadata={
                "template_id": template_id,
                "template_name": template_name,
            },
            ip_address=get_client_ip(self.request),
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

        return template.items.filter(
            parent__isnull=True
        ).prefetch_related("children")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["template"] = self.get_template()
        return context

    @transaction.atomic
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

        item = serializer.save(template=template)

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.item.created",
            description=(
                f"Folder '{item.name}' was created "
                f"in template '{template.name}'."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "item_id": str(item.id),
                "item_name": item.name,
                "parent_id": (
                    str(item.parent_id) if item.parent_id else None
                ),
                "position": item.position,
            },
            ip_address=get_client_ip(self.request),
        )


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

        return template

    @transaction.atomic
    def perform_update(self, serializer):
        template = self.check_management_permission()

        item = serializer.instance

        old_name = item.name
        old_parent_id = (
            str(item.parent_id) if item.parent_id else None
        )
        old_position = item.position

        item = serializer.save()

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.item.updated",
            description=(
                f"Folder '{item.name}' was updated "
                f"in template '{template.name}'."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "item_id": str(item.id),
                "old_name": old_name,
                "new_name": item.name,
                "old_parent_id": old_parent_id,
                "new_parent_id": (
                    str(item.parent_id) if item.parent_id else None
                ),
                "old_position": old_position,
                "new_position": item.position,
            },
            ip_address=get_client_ip(self.request),
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        template = self.check_management_permission()

        item_id = str(instance.id)
        item_name = instance.name
        parent_id = (
            str(instance.parent_id) if instance.parent_id else None
        )

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.item.deleted",
            description=(
                f"Folder '{item_name}' was deleted "
                f"from template '{template.name}'."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "item_id": item_id,
                "item_name": item_name,
                "parent_id": parent_id,
            },
            ip_address=get_client_ip(self.request),
        )

        instance.delete()
