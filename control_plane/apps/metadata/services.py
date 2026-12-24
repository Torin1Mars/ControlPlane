from pathlib import Path

from django.core.exceptions import ValidationError
from ..metadata.models import MetadataField, MetadataTemplate

from datetime import date
from decimal import Decimal, InvalidOperation


GENERAL_TEMPLATE_NAME = "General Files"


def _find_matching_templates(*, company, extension):
    """
    Return active FILE templates matching an extension.

    The extension comparison is performed in Python so that this
    service does not depend on database-specific JSONField lookups.
    """

    templates = MetadataTemplate.objects.filter(
        company=company,
        target_type=MetadataTemplate.TargetType.FILE,
        is_active=True,
    )

    return [
        template
        for template in templates
        if extension in {
            str(item).lower().lstrip(".")
            for item in template.file_extensions
        }
    ]


def _get_single_match(templates, *, extension, scope):
    """
    Return one matching template or raise an error if ambiguous.
    """

    if len(templates) > 1:
        names = ", ".join(
            sorted(template.name for template in templates)
        )

        raise ValidationError(
            f"Multiple {scope} metadata templates match "
            f"the extension '.{extension}': {names}. "
            "Please resolve the template configuration."
        )

    return templates[0] if templates else None



def _is_empty_value(value):
    """
    Treat missing-style values as empty for required-field validation.
    Zero and False are valid values.
    """
    return value is None or (
            isinstance(value, str) and not value.strip()
    )


def _validate_field_value(field, value):
    """
    Validate and normalize one metadata value.
    """

    field_type = field.field_type

    if field_type in (MetadataField.FieldType.TEXT,
                      MetadataField.FieldType.LONG_TEXT,
    ):
        if not isinstance(value, str):
            raise ValueError("Must be a text value.")

        return value.strip()

    if field_type == MetadataField.FieldType.INTEGER:
        if isinstance(value, bool):
            raise ValueError("Must be an integer.")

        try:
            converted = int(value)
        except (TypeError, ValueError):
            raise ValueError("Must be an integer.")

        # Reject values such as 12.5 instead of silently truncating them.
        if isinstance(value, float) and not value.is_integer():
            raise ValueError("Must be an integer.")

        if isinstance(value, str) and str(converted) != value.strip():
            raise ValueError("Must be a whole integer.")

        return converted

    if field_type == MetadataField.FieldType.DECIMAL:
        if isinstance(value, bool):
            raise ValueError("Must be a decimal number.")

        try:
            converted = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Must be a decimal number.")

        if not converted.is_finite():
            raise ValueError("Must be a finite decimal number.")

        # String storage preserves decimal precision in JSONField.
        return str(converted)

    if field_type == MetadataField.FieldType.BOOLEAN:
        if not isinstance(value, bool):
            raise ValueError("Must be true or false.")

        return value

    if field_type == MetadataField.FieldType.DATE:
        if isinstance(value, date):
            return value.isoformat()

        if not isinstance(value, str):
            raise ValueError("Must be a date in YYYY-MM-DD format.")

        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError("Must be a valid date in YYYY-MM-DD format.")

    if field_type == MetadataField.FieldType.CHOICE:
        if not isinstance(value, str):
            raise ValueError("Must be one of the configured choices.")

        if value not in field.options:
            raise ValueError(
                f"Must be one of: {', '.join(field.options)}."
            )

        return value

    raise ValueError(f"Unsupported metadata field type: {field_type}")


def validate_metadata_values(*, template, values):
    """
    Validate metadata values against the template's current active fields.

    Returns a normalized dictionary suitable for MetadataRecord.values.

    Rules:
    - Required active fields must have a non-empty value.
    - Unknown and inactive field keys are rejected.
    - Optional fields may be omitted.
    - Values are validated according to their configured field type.
    """

    if not template.is_active:
        raise ValidationError({
            "template": "The selected metadata template is inactive."
        })

    if not isinstance(values, dict):
        raise ValidationError({
            "values": "Metadata values must be a JSON object."
        })

    active_fields = list(
        template.fields.filter(is_active=True)
    )

    all_field_keys = set(
        template.fields.values_list("key", flat=True)
    )

    active_field_map = {
        field.key: field
        for field in active_fields
    }

    submitted_keys = set(values.keys())

    errors = {}

    # Reject keys that do not exist or refer to inactive fields.
    for key in submitted_keys:
        if key not in all_field_keys:
            errors[key] = "Unknown metadata field."

        elif key not in active_field_map:
            errors[key] = "This metadata field is inactive."

    normalized_values = {}

    for field in active_fields:
        key = field.key
        value = values.get(key)

        if _is_empty_value(value):
            if field.is_required:
                errors[key] = "This field is required."

            continue

        try:
            normalized_values[key] = _validate_field_value(
                field,
                value,
            )
        except ValueError as exc:
            errors[key] = str(exc)

    if errors:
        raise ValidationError({
            "values": [
                f"{field}: {message}"
                for field, message in errors.items()
            ]
        })

    return normalized_values


def select_metadata_template(*, company, filename, template_id=None):
    """
    Select a metadata template for an uploaded file.

    Priority:
    1. Explicitly selected template, if supplied.
    2. Matching company template.
    3. Matching system template.
    4. System General Files fallback.

    Company templates must belong to the supplied company.
    System templates must have company=None.
    """

    extension = Path(filename).suffix.lower().lstrip(".")

    if company is None:
        raise ValidationError(
            "A company is required to select a file metadata template."
        )

    if not extension:
        extension = ""

    # Explicit user selection overrides automatic selection.
    if template_id is not None:
        try:
            template = MetadataTemplate.objects.get(
                pk=template_id,
                target_type=MetadataTemplate.TargetType.FILE,
                is_active=True,
            )
        except MetadataTemplate.DoesNotExist:
            raise ValidationError(
                {"template": "Selected metadata template does not exist or is inactive."}
            )

        if template.company_id not in (None, company.pk):
            raise ValidationError(
                {"template": "Selected template does not belong to this company."}
            )

        return template

    # 1. Company-specific template.
    company_matches = _find_matching_templates(
        company=company,
        extension=extension,
    )

    selected = _get_single_match(
        company_matches,
        extension=extension,
        scope="company",
    )

    if selected:
        return selected

    # 2. System template.
    system_matches = _find_matching_templates(
        company=None,
        extension=extension,
    )

    selected = _get_single_match(
        system_matches,
        extension=extension,
        scope="system",
    )

    if selected:
        return selected

    # 3. General fallback template.
    try:
        return MetadataTemplate.objects.get(
            company=None,
            name=GENERAL_TEMPLATE_NAME,
            target_type=MetadataTemplate.TargetType.FILE,
            is_active=True,
        )
    except MetadataTemplate.DoesNotExist:
        raise ValidationError(
            "No matching metadata template was found, "
            "and the active system 'General Files' template "
            "is missing."
        )
