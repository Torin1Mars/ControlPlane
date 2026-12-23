from django.db.models import Q
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from ..models import (
    Project, ProjectFolder, ProjectFile,
    ProjectFolderTemplate, ProjectFolderTemplateItem,
)
from ...workspaces.models import Workspace
from ...companies.models import Company


class ProjectFolderSerializer(serializers.ModelSerializer):
    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
    )

    children = serializers.SerializerMethodField()

    parent = serializers.PrimaryKeyRelatedField(
        queryset=ProjectFolder.objects.none(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = ProjectFolder
        fields = [
            "id",
            "project",
            "parent",
            "name",
            "created_by",
            "created_by_email",
            "children",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "project",
            "created_by",
            "created_by_email",
            "children",
            "created_at",
            "updated_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        project = self.context.get("project")

        if project:
            self.fields["parent"].queryset = ProjectFolder.objects.filter(
                project=project
            )


    def get_children(self, obj):
        children_by_parent = self.context.get("folder_children", {})

        children = children_by_parent.get(obj.id, [])

        return ProjectFolderSerializer(
            children,
            many=True,
            context=self.context,
        ).data


    def validate_name(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Folder name cannot be empty."
            )

        return value

    def validate(self, attrs):
        project = self.context["project"]

        name = attrs.get(
            "name",
            self.instance.name if self.instance else None,
        )

        parent = attrs.get(
            "parent",
            self.instance.parent if self.instance else None,
        )

        # Prevent duplicate folder names in the same location.
        existing = ProjectFolder.objects.filter(
            project=project,
            parent=parent,
            name__iexact=name,
        )

        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)

        if existing.exists():
            raise serializers.ValidationError({
                "name": (
                    "A folder with this name already exists "
                    "in this location."
                )
            })

        # Prevent moving a folder into itself or one of its descendants.
        if self.instance and parent:
            if parent.pk == self.instance.pk:
                raise serializers.ValidationError({
                    "parent": "A folder cannot be its own parent."
                })

            descendants = set()
            pending = [self.instance.pk]

            while pending:
                current_id = pending.pop()

                child_ids = list(
                    ProjectFolder.objects.filter(
                        project=project,
                        parent_id=current_id,
                    ).values_list("id", flat=True)
                )

                for child_id in child_ids:
                    if child_id not in descendants:
                        descendants.add(child_id)
                        pending.append(child_id)

            if parent.pk in descendants:
                raise serializers.ValidationError({
                    "parent": (
                        "A folder cannot be moved inside "
                        "one of its own descendants."
                    )
                })

        return attrs
