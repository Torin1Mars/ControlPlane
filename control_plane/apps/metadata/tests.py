from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from types import SimpleNamespace
from rest_framework.test import APIRequestFactory

from ..metadata.services import select_metadata_template, validate_metadata_values

from rest_framework import status
from rest_framework.test import APITestCase

from ..companies.models import Company, CompanyMembership
from ..workspaces.models import Workspace
from ..projects.models import Project, ProjectFile
from ..metadata.permissions import CanManageCompanyMetadataTemplates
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

    def test_archived_company_template_is_hidden_from_list(self):
        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        response = self.client.get("/api/v1/metadata/templates/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        template_ids = [
            str(item["id"])
            for item in response.data
        ]

        self.assertNotIn(str(self.company_template.id), template_ids)

    def test_archived_company_metadata_record_cannot_be_retrieved(self):
        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        response = self.client.get(
            f"/api/v1/metadata/records/{self.record_a.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_archived_company_metadata_record_cannot_be_updated(self):
        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        response = self.client.patch(
            f"/api/v1/metadata/records/{self.record_a.id}/",
            {
                "values": {
                    "description": "Should not be updated",
                },
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.record_a.refresh_from_db()

        self.assertEqual(
            self.record_a.values["description"],
            "Company A part",
    )


class CompanyMetadataPermissionTests(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner@example.com",
            name="Owner",
            password="test-password",
        )

        self.admin = User.objects.create_user(
            email="admin@example.com",
            name="Admin",
            password="test-password",
        )

        self.member = User.objects.create_user(
            email="member@example.com",
            name="Member",
            password="test-password",
        )

        self.company = Company.objects.create(
            name="Permission Test Company",
            created_by=self.owner,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.admin,
            role=CompanyMembership.Role.ADMIN,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        self.permission = CanManageCompanyMetadataTemplates()
        self.factory = APIRequestFactory()

        self.view = SimpleNamespace(
            kwargs={"company_id": self.company.id}
        )

    def check_permission(self, user):
        request = self.factory.post("/")
        request.user = user

        return self.permission.has_permission(
            request,
            self.view,
        )

    def test_owner_can_manage_templates(self):
        self.assertTrue(self.check_permission(self.owner))

    def test_admin_can_manage_templates(self):
        self.assertTrue(self.check_permission(self.admin))

    def test_member_cannot_manage_templates(self):
        self.assertFalse(self.check_permission(self.member))


class CompanyMetadataTemplateAPITests(APITestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            email="template-owner@example.com",
            name="Template Owner",
            password="test-password",
        )

        self.admin = User.objects.create_user(
            email="template-admin@example.com",
            name="Template Admin",
            password="test-password",
        )

        self.member = User.objects.create_user(
            email="template-member@example.com",
            name="Template Member",
            password="test-password",
        )

        self.foreign_user = User.objects.create_user(
            email="foreign-user@example.com",
            name="Foreign User",
            password="test-password",
        )

        self.company = Company.objects.create(
            name="Template Test Company",
            created_by=self.owner,
        )

        self.foreign_company = Company.objects.create(
            name="Foreign Template Company",
            created_by=self.foreign_user,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.admin,
            role=CompanyMembership.Role.ADMIN,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        CompanyMembership.objects.create(
            company=self.foreign_company,
            user=self.foreign_user,
            role=CompanyMembership.Role.OWNER,
        )

        self.template = MetadataTemplate.objects.create(
            company=self.company,
            name="Existing Company Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["pdf"],
        )

        self.base_url = (
            f"/api/v1/companies/{self.company.id}/metadata/templates/"
        )

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_owner_can_create_template(self):
        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "name": "New CAD Template",
                "description": "Company CAD metadata",
                "target_type": "file",
                "file_extensions": ["step", "stp"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        self.assertTrue(
            MetadataTemplate.objects.filter(
                company=self.company,
                name="New CAD Template",
            ).exists()
        )

    def test_admin_can_create_template(self):
        self.authenticate(self.admin)

        response = self.client.post(
            self.base_url,
            {
                "name": "Admin CAD Template",
                "target_type": "file",
                "file_extensions": ["stp"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_member_cannot_create_template(self):
        self.authenticate(self.member)

        response = self.client.post(
            self.base_url,
            {
                "name": "Member Template",
                "target_type": "file",
                "file_extensions": ["step"],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_company_member_can_list_templates(self):
        self.authenticate(self.member)

        response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        template_ids = [item["id"] for item in response.data]

        self.assertIn(str(self.template.id), template_ids)

    def test_foreign_company_cannot_access_templates(self):
        self.authenticate(self.foreign_user)

        response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_can_update_template(self):
        self.authenticate(self.owner)

        response = self.client.patch(
            f"{self.base_url}{self.template.id}/",
            {
                "name": "Updated CAD Template",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.template.refresh_from_db()
        self.assertEqual(self.template.name, "Updated CAD Template")

    def test_member_cannot_update_template(self):
        self.authenticate(self.member)

        response = self.client.patch(
            f"{self.base_url}{self.template.id}/",
            {
                "name": "Unauthorized Update",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_deactivates_template(self):
        self.authenticate(self.owner)

        response = self.client.delete(
            f"{self.base_url}{self.template.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        self.template.refresh_from_db()
        self.assertFalse(self.template.is_active)


    def test_duplicate_company_extension_is_rejected(self):
        MetadataTemplate.objects.create(
            company=self.company,
            name="Existing STEP Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "name": "Another STEP Template",
                "target_type": "file",
                "file_extensions": ["step", "stp"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )



    def test_update_with_duplicate_extension_is_rejected(self):
        self.authenticate(self.owner)

        # Existing active template already owns "step".
        MetadataTemplate.objects.create(
            company=self.company,
            name="Existing STEP Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        another_template = MetadataTemplate.objects.create(
            company=self.company,
            name="Another CAD Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["igs"],
        )

        response = self.client.patch(
            f"{self.base_url}{another_template.id}/",
            {
                "file_extensions": ["step", "igs"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        another_template.refresh_from_db()

        # The rejected update must not modify the database.
        self.assertEqual(
            another_template.file_extensions,
            ["igs"],
        )

    def test_extension_from_inactive_template_can_be_reused(self):
        self.authenticate(self.owner)

        self.template.is_active = False
        self.template.save(update_fields=["is_active"])

        response = self.client.post(
            self.base_url,
            {
                "name": "Replacement STEP Template",
                "target_type": "file",
                "file_extensions": ["step"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

    def test_company_template_can_share_extension_with_system_template(self):
        self.authenticate(self.owner)

        MetadataTemplate.objects.create(
            company=None,
            name="System STEP Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        response = self.client.post(
            self.base_url,
            {
                "name": "Company STEP Template",
                "target_type": "file",
                "file_extensions": ["step"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )


    def test_archived_company_owner_cannot_list_templates(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        self.authenticate(self.owner)

        response = self.client.get(self.base_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_archived_company_owner_cannot_create_template(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "name": "Archived Company Template",
                "target_type": "file",
                "file_extensions": ["step"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_archived_company_owner_cannot_retrieve_template(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        self.authenticate(self.owner)

        response = self.client.get(
            f"{self.base_url}{self.template.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )


class CompanyMetadataFieldAPITests(APITestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            email="field-owner@example.com",
            name="Field Owner",
            password="test-password",
        )

        self.admin = User.objects.create_user(
            email="field-admin@example.com",
            name="Field Admin",
            password="test-password",
        )

        self.member = User.objects.create_user(
            email="field-member@example.com",
            name="Field Member",
            password="test-password",
        )

        self.foreign_user = User.objects.create_user(
            email="field-foreign@example.com",
            name="Foreign User",
            password="test-password",
        )

        self.company = Company.objects.create(
            name="Field Test Company",
            created_by=self.owner,
        )

        self.foreign_company = Company.objects.create(
            name="Foreign Field Company",
            created_by=self.foreign_user,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.admin,
            role=CompanyMembership.Role.ADMIN,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        CompanyMembership.objects.create(
            company=self.foreign_company,
            user=self.foreign_user,
            role=CompanyMembership.Role.OWNER,
        )

        self.template = MetadataTemplate.objects.create(
            company=self.company,
            name="Field Test Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        self.foreign_template = MetadataTemplate.objects.create(
            company=self.foreign_company,
            name="Foreign Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["pdf"],
        )

        self.field = MetadataField.objects.create(
            template=self.template,
            key="part_number",
            label="Part Number",
            field_type=MetadataField.FieldType.TEXT,
            is_required=True,
            position=10,
        )

        self.foreign_field = MetadataField.objects.create(
            template=self.foreign_template,
            key="document_number",
            label="Document Number",
            field_type=MetadataField.FieldType.TEXT,
        )

        self.base_url = (
            f"/api/v1/companies/{self.company.id}/metadata/"
            f"templates/{self.template.id}/fields/"
        )

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    def test_owner_can_create_field(self):
        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "key": "material",
                "label": "Material",
                "field_type": "text",
                "is_required": True,
                "position": 20,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        self.assertTrue(
            MetadataField.objects.filter(
                template=self.template,
                key="material",
            ).exists()
        )

    def test_admin_can_create_field(self):
        self.authenticate(self.admin)

        response = self.client.post(
            self.base_url,
            {
                "key": "revision",
                "label": "Revision",
                "field_type": "text",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_member_cannot_create_field(self):
        self.authenticate(self.member)

        response = self.client.post(
            self.base_url,
            {
                "key": "unauthorized_field",
                "label": "Unauthorized Field",
                "field_type": "text",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_can_list_fields(self):
        self.authenticate(self.member)

        response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        field_ids = [item["id"] for item in response.data]

        self.assertIn(str(self.field.id), field_ids)

    def test_owner_can_update_field(self):
        self.authenticate(self.owner)

        response = self.client.patch(
            f"{self.base_url}{self.field.id}/",
            {
                "label": "Updated Part Number",
                "is_required": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.field.refresh_from_db()

        self.assertEqual(self.field.label, "Updated Part Number")
        self.assertFalse(self.field.is_required)

    def test_member_cannot_update_field(self):
        self.authenticate(self.member)

        response = self.client.patch(
            f"{self.base_url}{self.field.id}/",
            {"label": "Unauthorized Update"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_owner_can_deactivate_field(self):
        self.authenticate(self.owner)

        response = self.client.delete(
            f"{self.base_url}{self.field.id}/"
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        self.field.refresh_from_db()

        self.assertFalse(self.field.is_active)

    def test_deactivated_field_remains_in_database(self):
        self.authenticate(self.owner)

        self.client.delete(
            f"{self.base_url}{self.field.id}/"
        )

        self.assertTrue(
            MetadataField.objects.filter(
                pk=self.field.id,
                template=self.template,
            ).exists()
        )

    def test_field_key_cannot_be_changed(self):
        self.authenticate(self.owner)

        response = self.client.patch(
            f"{self.base_url}{self.field.id}/",
            {"key": "new_part_number"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.field.refresh_from_db()
        self.assertEqual(self.field.key, "part_number")

    def test_invalid_choice_options_are_rejected(self):
        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "key": "document_type",
                "label": "Document Type",
                "field_type": "choice",
                "options": [],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_foreign_company_cannot_access_fields(self):
        self.authenticate(self.foreign_user)

        response = self.client.get(self.base_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_field_from_another_template_cannot_be_accessed(self):
        self.authenticate(self.owner)

        response = self.client.get(
            f"{self.base_url}{self.foreign_field.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_choice_options_are_normalized(self):
        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "key": "document_type",
                "label": "Document Type",
                "field_type": "choice",
                "options": [" Drawing ", " Specification "],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        field = MetadataField.objects.get(
            template=self.template,
            key="document_type",
        )

        self.assertEqual(
            field.options,
            ["Drawing", "Specification"],
        )

    def test_duplicate_choice_options_are_rejected(self):
        self.authenticate(self.owner)

        response = self.client.post(
            self.base_url,
            {
                "key": "document_type",
                "label": "Document Type",
                "field_type": "choice",
                "options": ["Drawing", "Drawing"],
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_field_type_cannot_change_when_metadata_records_exist(self):
        self.authenticate(self.owner)

        MetadataRecord.objects.create(
            template=self.template,
            values={"part_number": "TEST-001"},
            created_by=self.owner,
        )

        response = self.client.patch(
            f"{self.base_url}{self.field.id}/",
            {"field_type": "integer"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.field.refresh_from_db()

        self.assertEqual(
            self.field.field_type,
            MetadataField.FieldType.TEXT,
        )

    def test_member_cannot_deactivate_field(self):
        self.authenticate(self.member)

        response = self.client.delete(
            f"{self.base_url}{self.field.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.field.refresh_from_db()
        self.assertTrue(self.field.is_active)

    def test_archived_company_owner_cannot_list_fields(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        self.authenticate(self.owner)

        response = self.client.get(self.base_url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


    def test_archived_company_owner_cannot_retrieve_field(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        self.authenticate(self.owner)

        response = self.client.get(f"{self.base_url}{self.field.id}/")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
