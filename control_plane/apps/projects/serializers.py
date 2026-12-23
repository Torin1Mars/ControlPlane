import os
from django.db.models import Q
from rest_framework import serializers

from .models import (
    Project,
    ProjectFolder,
    ProjectFile,
    ProjectFolderTemplate,
    ProjectFolderTemplateItem,
)

from django.core.exceptions import ValidationError as DjangoValidationError

from ..workspaces.models import Workspace
from ..companies.models import Company


class ProjectSerializer(serializers.ModelSerializer):

    workspace = serializers.PrimaryKeyRelatedField(
        queryset=Workspace.objects.none()
    )

    folder_template = serializers.PrimaryKeyRelatedField(
        queryset=ProjectFolderTemplate.objects.none(),
        required=False,
        allow_null=True,
        write_only=True,
    )

    company_name = serializers.CharField(
        source="workspace.company.name",
        read_only=True,
    )

    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        request = self.context.get("request")

        if request and request.user.is_authenticated:
            self.fields["workspace"].queryset = Workspace.objects.filter(
                company__memberships__user=request.user
            ).distinct()

        self.fields["folder_template"].queryset = (
            ProjectFolderTemplate.objects.filter(
                Q(company__isnull=True)
                | Q(company__memberships__user=request.user)
            ).distinct()
        )

        # A project cannot be moved to another workspace after creation.
        if self.instance is not None:
            self.fields["workspace"].read_only = True

    def validate(self, attrs):
        folder_template = attrs.get("folder_template")

        if self.instance and "folder_template" in attrs:
            raise serializers.ValidationError({
                "folder_template": "A folder template can only be selected when creating a project."
            })

        if folder_template:
            workspace = attrs.get("workspace")

            if workspace and folder_template.company_id not in (
                    None,
                    workspace.company_id,
            ):
                raise serializers.ValidationError({
                    "folder_template": "This template does not belong to the selected company."
                })

        name = attrs.get(
            "name",
            self.instance.name if self.instance else None,
        )

        workspace = attrs.get(
            "workspace",
            self.instance.workspace if self.instance else None,
        )

        if name and workspace:
            existing = Project.objects.filter(
                workspace=workspace,
                name=name,
            )

            if self.instance:
                existing = existing.exclude(pk=self.instance.pk)

            if existing.exists():
                raise serializers.ValidationError({
                    "name": "A project with this name already exists in this workspace."
                })

        return attrs

    def create(self, validated_data):
        folder_template = validated_data.pop("folder_template", None)

        project = Project.objects.create(**validated_data)

        if folder_template:
            created_by = validated_data["created_by"]

            def copy_folder_items(items, parent=None):
                for item in items:
                    folder = ProjectFolder.objects.create(
                        project=project,
                        parent=parent,
                        name=item.name,
                        created_by=created_by,
                    )

                    children = item.children.all().order_by(
                        "position",
                        "name",
                    )

                    copy_folder_items(
                        children,
                        parent=folder,
                    )

            root_items = folder_template.items.filter(
                parent__isnull=True,
            ).order_by(
                "position",
                "name",
            )

            copy_folder_items(root_items)
        return project

    class Meta:
        model = Project
        fields = [
            "id",
            "workspace",
            "folder_template",
            "company_name",
            "name",
            "description",
            "status",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "company_name",
            "created_by",
            "created_by_email",
            "created_at",
            "updated_at",
        ]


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


class ProjectFolderTemplateItemSerializer(serializers.ModelSerializer):

    children = serializers.SerializerMethodField()

    parent = serializers.PrimaryKeyRelatedField(
        queryset=ProjectFolderTemplateItem.objects.none(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = ProjectFolderTemplateItem
        fields = [
            "id",
            "template",
            "parent",
            "name",
            "position",
            "children",
        ]

        read_only_fields = [
            "id",
            "template",
            "children",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        template = self.context.get("template")

        if template:
            self.fields["parent"].queryset = (
                ProjectFolderTemplateItem.objects.filter(
                    template=template
                )
            )

    def get_children(self, obj):
        children = obj.children.all()

        return ProjectFolderTemplateItemSerializer(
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
        template = self.context.get("template")

        if not template:
            raise serializers.ValidationError(
                "Template context is required."
            )

        name = attrs.get(
            "name",
            self.instance.name if self.instance else None,
        )

        parent = attrs.get(
            "parent",
            self.instance.parent if self.instance else None,
        )

        existing = ProjectFolderTemplateItem.objects.filter(
            template=template,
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

        if self.instance and parent:
            if parent.pk == self.instance.pk:
                raise serializers.ValidationError({
                    "parent": "A folder cannot be its own parent."
                })

            descendants = set()
            pending = [self.instance.pk]

            while pending:
                current_id = pending.pop()

                child_ids = (
                    ProjectFolderTemplateItem.objects.filter(
                        template=template,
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


class ProjectFolderTemplateSerializer(serializers.ModelSerializer):

    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
    )

    company_name = serializers.CharField(
        source="company.name",
        read_only=True,
        default=None,
    )

    is_system_template = serializers.BooleanField(
        read_only=True,
    )

    items = serializers.SerializerMethodField()

    class Meta:
        model = ProjectFolderTemplate
        fields = [
            "id",
            "company",
            "company_name",
            "name",
            "description",
            "created_by",
            "created_by_email",
            "is_system_template",
            "items",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "company",
            "company_name",
            "created_by",
            "created_by_email",
            "is_system_template",
            "items",
            "created_at",
            "updated_at",
        ]

    def get_items(self, obj):
        root_items = obj.items.filter(
            parent__isnull=True
        )

        return ProjectFolderTemplateItemSerializer(
            root_items,
            many=True,
            context={"template": obj},
        ).data

    def validate_name(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Template name cannot be empty."
            )

        # Determine the company scope.
        if self.instance:
            company_id = self.instance.company_id
        else:
            company_id = self.initial_data.get("company")

        if company_id:
            # Convert and validate the incoming company ID.
            try:
                company_id = Company._meta.pk.to_python(company_id)
            except (ValueError, TypeError, DjangoValidationError):
                raise serializers.ValidationError(
                    "Invalid company."
                )

            existing = ProjectFolderTemplate.objects.filter(
                company_id=company_id,
                name__iexact=value,
            )
        else:
            # System templates have no company.
            existing = ProjectFolderTemplate.objects.filter(
                company__isnull=True,
                name__iexact=value,
            )

        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)

        if existing.exists():
            raise serializers.ValidationError(
                "A template with this name already exists."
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
