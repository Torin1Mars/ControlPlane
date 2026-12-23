from django.db.models import Q
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from ..models import (
    Project, ProjectFolder, ProjectFile,
    ProjectFolderTemplate, ProjectFolderTemplateItem,
)
from ...workspaces.models import Workspace
from ...companies.models import Company


class ProjectFileSerializer(serializers.ModelSerializer):

    uploaded_by_email = serializers.EmailField(
        source="uploaded_by.email",
        read_only=True,
    )

    original_name = serializers.CharField(
        required=False,
        max_length=255,
    )

    folder = serializers.PrimaryKeyRelatedField(
        queryset=ProjectFolder.objects.none(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = ProjectFile
        fields = [
            "id",
            "project",
            "folder",
            "original_name",
            "uploaded_by",
            "uploaded_by_email",
            "file",
            "file_type",
            "file_size",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "project",
            "uploaded_by",
            "uploaded_by_email",
            "file_type",
            "file_size",
            "created_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        project = self.context.get("project")

        if project:
            self.fields["folder"].queryset = ProjectFolder.objects.filter(
                project=project
            )

    def validate_original_name(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "File name cannot be empty."
            )

        if "/" in value or "\\" in value:
            raise serializers.ValidationError(
                "File name cannot contain path separators."
            )

        if value in {".", ".."}:
            raise serializers.ValidationError(
                "Invalid file name."
            )

        return value


class ProjectFileBulkMoveSerializer(serializers.Serializer):
    file_ids = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
    )

    folder = serializers.UUIDField(
        required=True,
        allow_null=True,
    )

    def validate_file_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "Duplicate file IDs are not allowed."
            )

        return value


class ProjectFileBulkDeleteSerializer(serializers.Serializer):
    file_ids = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
    )

    def validate_file_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(
                "Duplicate file IDs are not allowed."
            )

        return value
