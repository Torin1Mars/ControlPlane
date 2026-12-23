from django.db.models import Q
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from ..models import (
    Project, ProjectFolder, ProjectFile,
    ProjectFolderTemplate, ProjectFolderTemplateItem,
)
from ...workspaces.models import Workspace
from ...companies.models import Company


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
