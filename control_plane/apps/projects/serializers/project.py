from django.db.models import Q
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from ..models import (
    Project, ProjectFolder, ProjectFile,
    ProjectFolderTemplate, ProjectFolderTemplateItem,
)
from ...workspaces.models import Workspace
from ...companies.models import Company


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
