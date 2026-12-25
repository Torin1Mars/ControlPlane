from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from ..metadata.services import select_metadata_template, validate_metadata_values

from rest_framework import status
from rest_framework.test import APITestCase

from ..companies.models import Company, CompanyMembership
from ..workspaces.models import Workspace
from ..projects.models import Project, ProjectFile
from ..metadata.models import (
    MetadataField,
    MetadataTemplate,
    MetadataRecord,
)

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


class MetadataAPITests(APITestCase):

    def setUp(self):
        # Create two independent users.
        self.user_a = User.objects.create_user(
            email="user_a@example.com",
            name="User A",
            password="test-password",
        )

        self.user_b = User.objects.create_user(
            email="user_b@example.com",
            name="User B",
            password="test-password",
        )

        # Create two independent companies.
        self.company_a = Company.objects.create(
            name="Company A",
            created_by=self.user_a,
        )

        self.company_b = Company.objects.create(
            name="Company B",
            created_by=self.user_b,
        )

        # Explicitly create company memberships.
        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.user_a,
            role=CompanyMembership.Role.OWNER,
        )

        CompanyMembership.objects.create(
            company=self.company_b,
            user=self.user_b,
            role=CompanyMembership.Role.OWNER,
        )

        # Create workspaces.
        self.workspace_a = Workspace.objects.create(
            company=self.company_a,
        )

        self.workspace_b = Workspace.objects.create(
            company=self.company_b,
        )

        # Create projects.
        self.project_a = Project.objects.create(
            workspace=self.workspace_a,
            name="Project A",
            created_by=self.user_a,
        )

        self.project_b = Project.objects.create(
            workspace=self.workspace_b,
            name="Project B",
            created_by=self.user_b,
        )

        # Create system template.
        self.system_template = MetadataTemplate.objects.create(
            company=None,
            name="System Test Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        MetadataField.objects.create(
            template=self.system_template,
            key="part_number",
            label="Part Number",
            field_type=MetadataField.FieldType.TEXT,
            is_required=True,
        )

        MetadataField.objects.create(
            template=self.system_template,
            key="description",
            label="Description",
            field_type=MetadataField.FieldType.LONG_TEXT,
        )

        # Create a company-specific template.
        self.company_template = MetadataTemplate.objects.create(
            company=self.company_a,
            name="Company A Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["pdf"],
        )

        # Create metadata records.
        self.record_a = MetadataRecord.objects.create(
            template=self.system_template,
            values={
                "part_number": "A-001",
                "description": "Company A part",
            },
            created_by=self.user_a,
            updated_by=self.user_a,
        )

        self.record_b = MetadataRecord.objects.create(
            template=self.system_template,
            values={
                "part_number": "B-001",
                "description": "Company B part",
            },
            created_by=self.user_b,
            updated_by=self.user_b,
        )

        # Link metadata records to project files.
        self.file_a = ProjectFile.objects.create(
            project=self.project_a,
            uploaded_by=self.user_a,
            original_name="part_a.step",
            metadata_record=self.record_a,
        )

        self.file_b = ProjectFile.objects.create(
            project=self.project_b,
            uploaded_by=self.user_b,
            original_name="part_b.step",
            metadata_record=self.record_b,
        )

        self.client.force_authenticate(user=self.user_a)

    def test_user_can_list_system_templates(self):
        response = self.client.get("/api/v1/metadata/templates/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        template_ids = [
            str(item["id"])
            for item in response.data
        ]

        self.assertIn(
            str(self.system_template.id),
            template_ids,
        )

    def test_user_can_see_own_company_template(self):
        response = self.client.get("/api/v1/metadata/templates/")

        template_ids = [
            str(item["id"])
            for item in response.data
        ]

        self.assertIn(
            str(self.company_template.id),
            template_ids,
        )

    def test_user_cannot_see_foreign_company_template(self):
        foreign_template = MetadataTemplate.objects.create(
            company=self.company_b,
            name="Company B Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["pdf"],
        )

        response = self.client.get("/api/v1/metadata/templates/")

        template_ids = [
            str(item["id"])
            for item in response.data
        ]

        self.assertNotIn(
            str(foreign_template.id),
            template_ids,
        )

    def test_user_can_retrieve_own_metadata_record(self):
        response = self.client.get(
            f"/api/v1/metadata/records/{self.record_a.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.assertEqual(
            response.data["values"]["part_number"],
            "A-001",
        )

    def test_user_cannot_retrieve_foreign_metadata_record(self):
        response = self.client.get(
            f"/api/v1/metadata/records/{self.record_b.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_user_can_update_own_metadata_record(self):
        response = self.client.patch(
            f"/api/v1/metadata/records/{self.record_a.id}/",
            {
                "values": {
                    "description": "Updated description",
                },
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.record_a.refresh_from_db()

        self.assertEqual(
            self.record_a.values["description"],
            "Updated description",
        )

        self.assertEqual(
            self.record_a.updated_by,
            self.user_a,
        )

    def test_invalid_metadata_values_are_rejected(self):
        response = self.client.patch(
            f"/api/v1/metadata/records/{self.record_a.id}/",
            {
                "values": {
                    "unknown_field": "Invalid",
                },
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_unauthenticated_user_cannot_access_templates(self):
        self.client.force_authenticate(user=None)

        response = self.client.get("/api/v1/metadata/templates/")

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )