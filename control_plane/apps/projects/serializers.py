
from rest_framework import serializers

from .models import Project,ProjectFolder, ProjectFile
from ..workspaces.models import Workspace


class ProjectSerializer(serializers.ModelSerializer):

    workspace = serializers.PrimaryKeyRelatedField(
        queryset=Workspace.objects.none()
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

        # A project cannot be moved to another workspace after creation.
        if self.instance is not None:
            self.fields["workspace"].read_only = True

    def validate(self, attrs):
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

    class Meta:
        model = Project
        fields = [
            "id",
            "workspace",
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
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "project",
            "created_by",
            "created_by_email",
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

        existing = ProjectFolder.objects.filter(
            project=project,
            parent=parent,
            name__iexact=name,
        )

        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)

        if existing.exists():
            raise serializers.ValidationError({
                "name": "A folder with this name already exists in this location."
            })

        return attrs


class ProjectFileSerializer(serializers.ModelSerializer):

    uploaded_by_email = serializers.EmailField(
        source="uploaded_by.email",
        read_only=True,
    )

    class Meta:
        model = ProjectFile
        fields = [
            "id",
            "project",
            "uploaded_by",
            "uploaded_by_email",
            "original_name",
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
            "original_name",
            "file_type",
            "file_size",
            "created_at",
        ]