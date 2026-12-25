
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
