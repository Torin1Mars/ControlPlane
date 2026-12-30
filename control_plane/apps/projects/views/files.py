import mimetypes

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date

from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ...metadata.models import MetadataRecord
from ..models import Project, ProjectFile, ProjectFolder
from ..serializers import (
    ProjectFileBulkDeleteSerializer,
    ProjectFileBulkMoveSerializer,
    ProjectFileSerializer,
)
from ...audit.services import get_client_ip, record_audit_event
from ..services.file_management import (
    bulk_delete_project_files,
    bulk_move_project_files,
    delete_stored_file,
    update_file_metadata,
)
from ..services.folder_tree import build_folder_search_query, get_folder_scope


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
        return get_folder_scope(project, folder_id)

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

        # Preserve existing folder behavior when search is not requested.
        if not search:
            if folder_id == "root":
                queryset = queryset.filter(folder__isnull=True)

            elif folder_id:
                queryset = queryset.filter(folder_id=folder_id)

        else:
            # Search mode: resolve the selected folder and its descendants.
            folder_ids = self.get_folder_scope(project, folder_id)

            if folder_ids is not None:
                queryset = queryset.filter(folder_id__in=folder_ids)

            queryset = queryset.filter(original_name__icontains=search)

        # File type accepts one extension or a comma-separated list.
        file_type_param = self.request.query_params.get("file_type")
        if file_type_param is not None:
            file_types = [
                value.strip().lower().lstrip(".")
                for value in file_type_param.split(",")
                if value.strip().lstrip(".")
            ]
            if not file_types:
                raise ValidationError({
                    "file_type": "Provide at least one file extension."
                })
            queryset = queryset.filter(file_type__in=file_types)

        # Date filters are inclusive and use the file's upload date.
        date_from_value = self.request.query_params.get("date_from")
        date_to_value = self.request.query_params.get("date_to")
        date_from = parse_date(date_from_value) if date_from_value else None
        date_to = parse_date(date_to_value) if date_to_value else None

        if date_from_value and date_from is None:
            raise ValidationError({
                "date_from": "Enter a valid date in YYYY-MM-DD format."
            })
        if date_to_value and date_to is None:
            raise ValidationError({
                "date_to": "Enter a valid date in YYYY-MM-DD format."
            })
        if date_from and date_to and date_from > date_to:
            raise ValidationError({
                "date_to": "The end date must be on or after the start date."
            })
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        # Whitelist ordering fields; never pass arbitrary query input to order_by.
        ordering = self.request.query_params.get("ordering")
        allowed_ordering = {
            "name": "original_name",
            "file_type": "file_type",
            "file_size": "file_size",
            "created_at": "created_at",
        }
        if ordering:
            descending = ordering.startswith("-")
            field = ordering[1:] if descending else ordering
            if field not in allowed_ordering:
                raise ValidationError({
                    "ordering": (
                        "Unsupported ordering. Choose name, file_type, "
                        "file_size, or created_at; prefix with '-' for descending."
                    )
                })
            order_field = allowed_ordering[field]
            queryset = queryset.order_by(
                f"-{order_field}" if descending else order_field,
                "id",
            )

        return queryset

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

        folders = ProjectFolder.objects.filter(
            project=project,
        ).filter(build_folder_search_query(search))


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

        # These were selected and validated by the serializer.
        metadata_template = serializer.metadata_template
        metadata_values = serializer.metadata_values

        # First save the physical file and its ProjectFile record.
        project_file = serializer.save(
            project=project,
            uploaded_by=self.request.user,
            original_name=uploaded_file.name,
        )

        try:
            # Create the associated metadata record.
            metadata_record = MetadataRecord.objects.create(
                template=metadata_template,
                values=metadata_values,
                created_by=self.request.user,
                updated_by=self.request.user,
            )

            # Link metadata to the uploaded file.
            project_file.metadata_record = metadata_record
            project_file.save(update_fields=["metadata_record"])

        except Exception:
            # The database transaction will roll back, but Silo won't.
            delete_stored_file(project_file)
            raise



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

        serializer = ProjectFileBulkMoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file_ids = serializer.validated_data["file_ids"]
        folder_id = serializer.validated_data["folder"]

        result = bulk_move_project_files(project, file_ids, folder_id)
        moved_count = result["moved_count"]
        moved_file_ids = result["file_ids"]
        destination_folder = result["destination_folder"]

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
                    "file_ids": [str(file_id) for file_id in moved_file_ids],
                    "moved_count": moved_count,
                    "destination_folder_id": (
                        str(destination_folder.id) if destination_folder else None
                    ),
                },
                ip_address=get_client_ip(request),
            )

        return Response({
            "moved_count": moved_count,
            "file_ids": [str(file_id) for file_id in moved_file_ids],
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

        serializer = ProjectFileBulkDeleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file_ids = serializer.validated_data["file_ids"]
        result = bulk_delete_project_files(project, file_ids)
        deleted_file_ids = result["file_ids"]
        deleted_count = result["deleted_count"]

        record_audit_event(
            actor=request.user,
            company=project.workspace.company,
            event_type="project.files.bulk_deleted",
            description=(
                f"{deleted_count} files were deleted "
                f"from project '{project.name}'."
            ),
            metadata={
                "project_id": str(project.id),
                "file_ids": deleted_file_ids,
                "deleted_count": deleted_count,
            },
            ip_address=get_client_ip(request),
        )

        return Response({
            "deleted_count": deleted_count,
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

        # Delete the physical file from Silo.
        delete_stored_file(instance)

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

        # Keep filename-derived metadata synchronized.
        update_file_metadata(updated_file, old_name)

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
                project__workspace__company__is_archived=False,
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
                project__workspace__company__is_archived=False,
                project_id=project_id,
            ),
            pk=file_id,
        )

        # Delete the actual object from Silo storage first.
        delete_stored_file(project_file)

        # Delete the database record only after storage deletion succeeds.
        project_file.delete()

        return Response(status=204)
