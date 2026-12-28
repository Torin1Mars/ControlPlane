
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import MetadataTemplate, MetadataField, MetadataRecord
from .services import validate_metadata_values


class MetadataFieldSerializer(serializers.ModelSerializer):
    class Meta:
        model = MetadataField
        fields = [
            "id",
            "key",
            "label",
            "field_type",
            "is_required",
            "position",
            "help_text",
            "options",
            "unit",
        ]
        read_only_fields = fields


class MetadataTemplateSerializer(serializers.ModelSerializer):
    metadata_fields = serializers.SerializerMethodField()

    class Meta:
        model = MetadataTemplate
        fields = [
            "id",
            "company",
            "name",
            "description",
            "target_type",
            "file_extensions",
            "is_active",
            "metadata_fields",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_metadata_fields(self, obj):
        active_fields = obj.fields.filter(
            is_active=True
        ).order_by("position", "label")

        return MetadataFieldSerializer(
            active_fields,
            many=True,
        ).data


class MetadataRecordSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(
        source="template.name",
        read_only=True,
    )

    created_by_email = serializers.EmailField(
        source="created_by.email",
        read_only=True,
        allow_null=True,
    )

    updated_by_email = serializers.EmailField(
        source="updated_by.email",
        read_only=True,
        allow_null=True,
    )


    def create(self, validated_data):
        raise serializers.ValidationError(
            "Metadata records cannot be created through this endpoint."
        )

    class Meta:
        model = MetadataRecord
        fields = [
            "id",
            "template",
            "template_name",
            "values",
            "created_by",
            "created_by_email",
            "updated_by",
            "updated_by_email",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "template",
            "template_name",
            "created_by",
            "created_by_email",
            "updated_by",
            "updated_by_email",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        # Metadata records are created during file upload.
        # This serializer only handles their subsequent updates.
        if "values" not in attrs:
            return attrs

        if self.instance is None:
            raise serializers.ValidationError(
                "Metadata records cannot be created through this endpoint."
            )

        # Merge submitted values with existing values so PATCH
        # validates the complete resulting metadata record.
        current_values = self.instance.values or {}
        submitted_values = attrs["values"]

        combined_values = {
            **current_values,
            **submitted_values,
        }

        try:
            attrs["values"] = validate_metadata_values(
                template=self.instance.template,
                values=combined_values,
            )
        except DjangoValidationError as exc:
            if hasattr(exc, "message_dict"):
                detail = exc.message_dict
            else:
                detail = {"values": exc.messages}

            raise serializers.ValidationError(detail)

        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")

        if request and request.user.is_authenticated:
            validated_data["updated_by"] = request.user

        return super().update(instance, validated_data)


class CompanyMetadataTemplateSerializer(serializers.ModelSerializer):
    """
    Serializer for creating and updating company-owned
    FILE metadata templates.
    """

    class Meta:
        model = MetadataTemplate
        fields = [
            "id",
            "name",
            "description",
            "target_type",
            "file_extensions",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
        ]

    def validate_target_type(self, value):
        if value != MetadataTemplate.TargetType.FILE:
            raise serializers.ValidationError(
                "Company template management currently supports FILE templates only."
            )

        return value

    def validate_file_extensions(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError(
                "File extensions must be provided as a list."
            )

        normalized = []

        for extension in value:
            if not isinstance(extension, str):
                raise serializers.ValidationError(
                    "Each file extension must be a string."
                )

            extension = extension.strip().lower().lstrip(".")

            if not extension:
                raise serializers.ValidationError(
                    "File extensions cannot be empty."
                )

            if extension in normalized:
                raise serializers.ValidationError(
                    f"Duplicate file extension: {extension}"
                )

            normalized.append(extension)

        return normalized

    def validate(self, attrs):
        """
        Prevent overlapping extensions between active templates
        belonging to the same company.

        System templates are intentionally excluded because
        company templates have priority during automatic selection.
        """

        company = (
            self.instance.company
            if self.instance
            else self.context.get("company")
        )

        if company is None:
            # Company is assigned by the view during creation.
            # The view must provide it in serializer context.
            return attrs

        extensions = attrs.get(
            "file_extensions",
            self.instance.file_extensions if self.instance else [],
        )

        is_active = attrs.get(
            "is_active",
            self.instance.is_active if self.instance else True,
        )

        if not is_active:
            return attrs

        normalized_extensions = {
            str(extension).strip().lower().lstrip(".")
            for extension in extensions
        }

        if not normalized_extensions:
            return attrs

        conflicting_templates = MetadataTemplate.objects.filter(
            company=company,
            target_type=MetadataTemplate.TargetType.FILE,
            is_active=True,
        )

        if self.instance:
            conflicting_templates = conflicting_templates.exclude(
                pk=self.instance.pk
            )

        conflicts = []

        for template in conflicting_templates:
            existing_extensions = {
                str(extension).strip().lower().lstrip(".")
                for extension in template.file_extensions
            }

            overlapping = normalized_extensions & existing_extensions

            if overlapping:
                conflicts.append(
                    f"{template.name}: "
                    f"{', '.join(sorted(overlapping))}"
                )

        if conflicts:
            raise serializers.ValidationError({
                "file_extensions": (
                        "These extensions are already assigned to active "
                        "company templates: "
                        + "; ".join(conflicts)
                )
            })

        return attrs



class MetadataFieldManagementSerializer(serializers.ModelSerializer):
    """
    Serializer for creating and updating fields belonging
    to company-owned metadata templates.
    """

    class Meta:
        model = MetadataField
        fields = [
            "id",
            "template",
            "key",
            "label",
            "field_type",
            "is_required",
            "is_active",
            "position",
            "help_text",
            "options",
            "unit",
        ]

        read_only_fields = [
            "id",
            "template",
        ]

    def validate(self, attrs):
        # Field keys can be assigned during creation,
        # but cannot be changed afterwards.
        if self.instance and "key" in attrs:
            if attrs["key"] != self.instance.key:
                raise serializers.ValidationError({
                    "key": "Field keys cannot be changed after creation."
                })

        field_type = attrs.get(
            "field_type",
            self.instance.field_type if self.instance else None,
        )

        options = attrs.get(
            "options",
            self.instance.options if self.instance else [],
        )

        if field_type == MetadataField.FieldType.CHOICE:

            if not isinstance(options, list) or not options:
                raise serializers.ValidationError({
                    "options": "Choice fields must have at least one option."
                })

            if any(
                    not isinstance(option, str) or not option.strip()
                    for option in options
            ):
                raise serializers.ValidationError({
                    "options": "Every choice option must be a non-empty string."
                })

            normalized_options = [
                option.strip() for option in options
            ]

            if len(set(normalized_options)) != len(normalized_options):
                raise serializers.ValidationError({
                    "options": "Choice options must be unique."
                })

            attrs["options"] = normalized_options

        elif options:
            raise serializers.ValidationError({
                "options": "Options are only supported for choice fields."
            })

        # Prevent changing field types after records exist.
        if (
                self.instance
                and "field_type" in attrs
                and attrs["field_type"] != self.instance.field_type
                and self.instance.template.records.exists()
        ):
            raise serializers.ValidationError({
                "field_type": (
                    "Field type cannot be changed after metadata records "
                    "have been created. Deactivate the field instead."
                )
            })

        return attrs

