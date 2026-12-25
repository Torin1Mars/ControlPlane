from rest_framework import serializers
from django.core.exceptions import ValidationError as DjangoValidationError

from ..models import (
     ProjectFolder, ProjectFile,
)

from ...metadata.services import (
    select_metadata_template,
    validate_metadata_values,
)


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

    metadata_template_id = serializers.UUIDField(
        required=False,
        write_only=True,
    )

    metadata_values = serializers.JSONField(
        required=False,
        write_only=True,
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
            "metadata_template_id",
            "metadata_values",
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


    def validate(self, attrs):
        # Metadata input is supported only when creating a new file.
        if self.instance is not None:
            if "metadata_template_id" in attrs or "metadata_values" in attrs:
                raise serializers.ValidationError({
                    "metadata": "Metadata can only be supplied during file upload."
                })
            return attrs

        uploaded_file = attrs.get("file")

        if uploaded_file is None:
            return attrs

        project = self.context.get("project")

        if project is None:
            raise serializers.ValidationError({
                "project": "Project context is required."
            })

        template_id = attrs.pop("metadata_template_id", None)
        metadata_values = attrs.pop("metadata_values", {})

        company = project.workspace.company

        try:
            template = select_metadata_template(
                company=company,
                filename=uploaded_file.name,
                template_id=template_id,
            )

            normalized_values = validate_metadata_values(
                template=template,
                values=metadata_values,
            )

        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                errors = exc.message_dict
            else:
                errors = exc.messages

            raise serializers.ValidationError(errors)

        # Keep these separately for the upload view.
        self.metadata_template = template
        self.metadata_values = normalized_values

        return attrs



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
