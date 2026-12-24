from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from ..companies.models import Company
from ..metadata.models import MetadataField, MetadataTemplate
from ..metadata.services import select_metadata_template, validate_metadata_values

# Create your tests here.

User = get_user_model()

class MetadataTemplateSelectionTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="metadata-test@example.com",
            name="Metadata Test User",
            password="test-password",
        )

        self.company = Company.objects.create(
            name="Metadata Test Company",
            created_by=self.user,
        )

        self.system_step_template = MetadataTemplate.objects.create(
            company=None,
            name="System STEP",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step", "stp"],
        )

        self.general_template = MetadataTemplate.objects.create(
            company=None,
            name="General Files",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=[],
        )

    def test_company_template_has_priority(self):
        company_template = MetadataTemplate.objects.create(
            company=self.company,
            name="Company STEP",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        selected = select_metadata_template(
            company=self.company,
            filename="assembly.STEP",
        )

        self.assertEqual(selected, company_template)

    def test_system_template_is_used_when_company_has_no_match(self):
        selected = select_metadata_template(
            company=self.company,
            filename="assembly.stp",
        )

        self.assertEqual(selected, self.system_step_template)

    def test_general_template_is_used_as_fallback(self):
        selected = select_metadata_template(
            company=self.company,
            filename="notes.txt",
        )

        self.assertEqual(selected, self.general_template)

    def test_explicit_template_overrides_automatic_selection(self):
        company_template = MetadataTemplate.objects.create(
            company=self.company,
            name="Custom STEP",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        selected = select_metadata_template(
            company=self.company,
            filename="assembly.step",
            template_id=self.general_template.id,
        )

        self.assertEqual(selected, self.general_template)

    def test_foreign_company_template_is_rejected(self):
        another_company = Company.objects.create(
            name="Another Company",
            created_by=self.user,
        )

        foreign_template = MetadataTemplate.objects.create(
            company=another_company,
            name="Foreign STEP",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        with self.assertRaises(ValidationError):
            select_metadata_template(
                company=self.company,
                filename="assembly.step",
                template_id=foreign_template.id,
            )

    def test_ambiguous_company_templates_raise_error(self):
        MetadataTemplate.objects.create(
            company=self.company,
            name="Company STEP A",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        MetadataTemplate.objects.create(
            company=self.company,
            name="Company STEP B",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        with self.assertRaises(ValidationError):
            select_metadata_template(
                company=self.company,
                filename="assembly.step",
            )


class MetadataValuesValidationTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(
            email="metadata-validation@example.com",
            name="Metadata Validation User",
            password="test-password",
        )

        self.company = Company.objects.create(
            name="Metadata Validation Company",
            created_by=self.user,
        )

        self.template = MetadataTemplate.objects.create(
            company=self.company,
            name="Validation Test Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        MetadataField.objects.create(
            template=self.template,
            key="part_number",
            label="Part Number",
            field_type=MetadataField.FieldType.TEXT,
            is_required=True,
            position=10,
        )

        MetadataField.objects.create(
            template=self.template,
            key="quantity",
            label="Quantity",
            field_type=MetadataField.FieldType.INTEGER,
            position=20,
        )

        MetadataField.objects.create(
            template=self.template,
            key="weight",
            label="Weight",
            field_type=MetadataField.FieldType.DECIMAL,
            position=30,
        )

        MetadataField.objects.create(
            template=self.template,
            key="is_approved",
            label="Approved",
            field_type=MetadataField.FieldType.BOOLEAN,
            position=40,
        )

        MetadataField.objects.create(
            template=self.template,
            key="issue_date",
            label="Issue Date",
            field_type=MetadataField.FieldType.DATE,
            position=50,
        )

        MetadataField.objects.create(
            template=self.template,
            key="document_type",
            label="Document Type",
            field_type=MetadataField.FieldType.CHOICE,
            options=["Drawing", "Specification", "Report"],
            position=60,
        )

    def test_valid_values_are_normalized(self):
        values = {
            "part_number": "  BR-001  ",
            "quantity": 12,
            "weight": "15.250",
            "is_approved": False,
            "issue_date": "2026-12-24",
            "document_type": "Drawing",
        }

        result = validate_metadata_values(
            template=self.template,
            values=values,
        )

        self.assertEqual(result["part_number"], "BR-001")
        self.assertEqual(result["quantity"], 12)
        self.assertEqual(result["weight"], "15.250")
        self.assertIs(result["is_approved"], False)
        self.assertEqual(result["issue_date"], "2026-12-24")
        self.assertEqual(result["document_type"], "Drawing")

    def test_missing_required_field_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_metadata_values(
                template=self.template,
                values={},
            )

    def test_invalid_integer_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_metadata_values(
                template=self.template,
                values={
                    "part_number": "BR-001",
                    "quantity": "not-a-number",
                },
            )

    def test_invalid_choice_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_metadata_values(
                template=self.template,
                values={
                    "part_number": "BR-001",
                    "document_type": "Invoice",
                },
            )

    def test_unknown_field_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_metadata_values(
                template=self.template,
                values={
                    "part_number": "BR-001",
                    "unknown_field": "value",
                },
            )

    def test_inactive_field_is_rejected(self):
        field = self.template.fields.get(key="quantity")
        field.is_active = False
        field.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            validate_metadata_values(
                template=self.template,
                values={
                    "part_number": "BR-001",
                    "quantity": 10,
                },
            )

    def test_optional_fields_can_be_omitted(self):
        result = validate_metadata_values(
            template=self.template,
            values={
                "part_number": "BR-001",
            },
        )

        self.assertEqual(
            result,
            {"part_number": "BR-001"},
        )

    def test_zero_and_false_are_valid_values(self):
        result = validate_metadata_values(
            template=self.template,
            values={
                "part_number": "BR-001",
                "quantity": 0,
                "is_approved": False,
            },
        )

        self.assertEqual(result["quantity"], 0)
        self.assertIs(result["is_approved"], False)
