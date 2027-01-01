import os

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Company, CompanyMembership
from ..accounts.models import User
from ..audit.models import AuditEvent
from ..workspaces.models import Workspace

from datetime import timedelta

from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import CompanyDeletionRequest

from .services.company_deletion import (
    request_company_deletion,
    cancel_company_deletion,
)

from django.core.files.base import ContentFile
from django.core.files.storage import storages

from ..projects.models.project import Project
from ..projects.models.files import ProjectFile

from .models import CompanyDeletionStorageObject
from .services.company_storage_cleanup import (
    create_company_storage_inventory,
    delete_company_storage_object,
    delete_company_storage_objects,
)

from unittest.mock import Mock, patch


# Create your tests here.cls


class CompaniesAPITests(APITestCase):

    def setUp(self):

        api_ver = os.getenv("API_VERSION", "v1")

        self.password = "StrongTestPassword123!"

        self.owner = User.objects.create_user(
            email="owner@example.com",
            password=self.password,
            name="Company Owner",
        )

        self.member = User.objects.create_user(
            email="member@example.com",
            password=self.password,
            name="Company Member",
        )

        self.other_user = User.objects.create_user(
            email="other@example.com",
            password=self.password,
            name="Other User",
        )

        self.company = Company.objects.create(
            name="Test Engineering Ltd.",
            created_by=self.owner,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        self.url = f"/api/{api_ver}/companies/"

    def authenticate(self, user):
        self.client.force_authenticate(user=user)

    # 1. Company creation

    def test_owner_can_create_company(self):
        self.authenticate(self.owner)

        response = self.client.post(
            self.url,
            {"name": "New Engineering Ltd."},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        company = Company.objects.get(
            name="New Engineering Ltd."
        )

        self.assertEqual(company.created_by, self.owner)

        self.assertTrue(
            CompanyMembership.objects.filter(
                company=company,
                user=self.owner,
                role=CompanyMembership.Role.OWNER,
            ).exists()
        )

        # Verify that a workspace was automatically created
        workspace = Workspace.objects.get(company=company)

        self.assertEqual(
            workspace.status,
            Workspace.Status.READY,
        )

    # 2. Company listing

    def test_user_sees_only_companies_they_belong_to(self):
        self.authenticate(self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], self.company.id)

    # 3. Member access

    def test_member_can_see_company(self):
        self.authenticate(self.member)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    # 4. Company isolation

    def test_unrelated_user_cannot_see_company(self):
        self.authenticate(self.other_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 0)

    # 5. Unauthenticated access

    def test_unauthenticated_user_cannot_list_companies(self):
        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )


class CompanyArchiveAPITests(APITestCase):

    def setUp(self):
        # Company owner
        self.owner = User.objects.create_user(
            email="company_owner@example.com",
            name="Company Owner",
            password="TestPassword123!",
        )

        # Another company member
        self.member = User.objects.create_user(
            email="company_member@example.com",
            name="Company Member",
            password="TestPassword123!",
        )

        # Company
        self.company = Company.objects.create(
            name="Archive Test Company",
            created_by=self.owner,
        )

        # Owner membership
        CompanyMembership.objects.create(
            company=self.company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        # Member membership
        CompanyMembership.objects.create(
            company=self.company,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        # Workspace
        self.workspace = Workspace.objects.create(
            company=self.company,
            status=Workspace.Status.READY,
        )

        self.archive_url = reverse(
            "company-archive",
            kwargs={"company_id": self.company.id},
        )

        self.list_url = reverse("company-list-create")

    # --------------------------------------------------
    # Archive tests
    # --------------------------------------------------

    def test_owner_can_archive_company(self):

        self.client.force_authenticate(user=self.owner)

        response = self.client.post(self.archive_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        self.company.refresh_from_db()

        self.assertTrue(self.company.is_archived)
        self.assertIsNotNone(self.company.archived_at)
        self.assertEqual(self.company.archived_by, self.owner)

    def test_non_owner_cannot_archive_company(self):

        self.client.force_authenticate(user=self.member)

        response = self.client.post(self.archive_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.company.refresh_from_db()

        self.assertFalse(self.company.is_archived)
        self.assertIsNone(self.company.archived_at)

    def test_unauthenticated_user_cannot_archive_company(self):

        self.client.force_authenticate(user=None)

        response = self.client.post(self.archive_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_already_archived_company_cannot_be_archived_again(self):

        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        self.client.force_authenticate(user=self.owner)

        response = self.client.post(self.archive_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    # --------------------------------------------------
    # Company list tests
    # --------------------------------------------------

    def test_archived_company_is_hidden_from_company_list(self):

        self.client.force_authenticate(user=self.owner)

        # Initially company should be visible
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        # Archive company
        self.client.post(self.archive_url)

        # Company should disappear from normal list
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 0)

    # --------------------------------------------------
    # Audit event tests
    # --------------------------------------------------

    def test_archiving_company_creates_audit_event(self):

        self.client.force_authenticate(user=self.owner)

        response = self.client.post(self.archive_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        event = AuditEvent.objects.get(
            event_type="company.archived",
            company=self.company,
        )

        self.assertEqual(event.actor, self.owner)

        self.assertEqual(
            event.metadata["company_id"],
            self.company.id,
        )

        self.assertEqual(
            event.metadata["company_name"],
            self.company.name,
        )


class CompanyDeletionServiceTests(APITestCase):

    def setUp(self):
        self.owner = User.objects.create_user(
            email="deletion-owner@example.com",
            name="Deletion Owner",
            password="TestPassword123!",
        )

        self.member = User.objects.create_user(
            email="deletion-member@example.com",
            name="Deletion Member",
            password="TestPassword123!",
        )

        self.company = Company.objects.create(
            name="Deletion Test Company",
            created_by=self.owner,
            is_archived=True,
            archived_at=timezone.now(),
            archived_by=self.owner,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        CompanyMembership.objects.create(
            company=self.company,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        self.workspace = Workspace.objects.create(
            company=self.company,
            status=Workspace.Status.READY,
        )

        self.project = Project.objects.create(
            workspace=self.workspace,
            name="Inventory Test Project",
            created_by=self.owner,
        )

    def create_project_file(self, *, project=None, filename="part.step"):
        return ProjectFile.objects.create(
            project=project or self.project,
            uploaded_by=self.owner,
            original_name=filename,
            file=ContentFile(
                b"test engineering file content",
                name=filename,
            ),
        )

    def test_owner_can_request_deletion_of_archived_company(self):
        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        self.assertEqual(
            deletion_request.company,
            self.company,
        )

        self.assertEqual(
            deletion_request.status,
            CompanyDeletionRequest.Status.SCHEDULED,
        )

    def test_non_owner_cannot_request_company_deletion(self):
        with self.assertRaises(PermissionDenied):
            request_company_deletion(
                company_id=self.company.id,
                user=self.member,
            )

        self.assertEqual(
            CompanyDeletionRequest.objects.count(),
            0,
        )

    def test_unarchived_company_cannot_be_scheduled_for_deletion(self):
        self.company.is_archived = False
        self.company.save(update_fields=["is_archived"])

        with self.assertRaises(ValidationError):
            request_company_deletion(
                company_id=self.company.id,
                user=self.owner,
            )

        self.assertEqual(
            CompanyDeletionRequest.objects.count(),
            0,
        )

    def test_duplicate_active_deletion_request_is_rejected(self):
        request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        with self.assertRaises(ValidationError):
            request_company_deletion(
                company_id=self.company.id,
                user=self.owner,
            )

        self.assertEqual(
            CompanyDeletionRequest.objects.count(),
            1,
        )

    def test_deletion_is_scheduled_exactly_30_days_later(self):
        before_request = timezone.now()

        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        after_request = timezone.now()

        earliest_expected = before_request + timedelta(days=30)
        latest_expected = after_request + timedelta(days=30)

        self.assertGreaterEqual(
            deletion_request.scheduled_deletion_at,
            earliest_expected,
        )

        self.assertLessEqual(
            deletion_request.scheduled_deletion_at,
            latest_expected,
        )

    def test_different_companies_can_have_independent_requests(self):
        second_company = Company.objects.create(
            name="Second Deletion Company",
            created_by=self.owner,
            is_archived=True,
            archived_at=timezone.now(),
            archived_by=self.owner,
        )

        CompanyMembership.objects.create(
            company=second_company,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        first_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        second_request = request_company_deletion(
            company_id=second_company.id,
            user=self.owner,
        )

        self.assertNotEqual(first_request.id, second_request.id)

        self.assertEqual(
            CompanyDeletionRequest.objects.count(),
            2,
        )

    def test_owner_can_cancel_scheduled_deletion(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        result = cancel_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        deletion_request.refresh_from_db()
        self.company.refresh_from_db()

        self.assertEqual(
            result.status,
            CompanyDeletionRequest.Status.CANCELLED,
        )
        self.assertIsNotNone(deletion_request.cancelled_at)
        self.assertTrue(self.company.is_archived)


    def test_non_owner_cannot_cancel_deletion(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        with self.assertRaises(PermissionDenied):
            cancel_company_deletion(
                company_id=self.company.id,
                user=self.member,
            )

    def test_cannot_cancel_when_no_scheduled_request_exists(self):
        self.company.is_archived = True
        self.company.save(update_fields=["is_archived"])

        with self.assertRaises(ValidationError):
            cancel_company_deletion(
                company_id=self.company.id,
                user=self.owner,
            )

    def test_expired_deletion_request_cannot_be_cancelled(self):
        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        deletion_request.scheduled_deletion_at = (
                timezone.now() - timedelta(seconds=1)
        )
        deletion_request.save(update_fields=["scheduled_deletion_at"])

        with self.assertRaises(ValidationError):
            cancel_company_deletion(
                company_id=self.company.id,
                user=self.owner,
            )

    def test_inventory_records_all_company_files(self):
            file_a = self.create_project_file(filename="part_a.step")
            file_b = self.create_project_file(filename="part_b.step")

            deletion_request = request_company_deletion(
                company_id=self.company.id,
                user=self.owner,
            )

            result = create_company_storage_inventory(
                deletion_request=deletion_request,
            )

            storage = storages["default"]

            self.assertEqual(result["created_count"], 2)
            self.assertEqual(result["existing_count"], 0)
            self.assertEqual(result["total_count"], 2)
            self.assertEqual(
                result["bucket_name"],
                storage.bucket_name,
            )

            inventory_keys = set(
                CompanyDeletionStorageObject.objects.filter(
                    deletion_request=deletion_request,
                ).values_list("object_key", flat=True)
            )

            self.assertEqual(
                inventory_keys,
                {file_a.file.name, file_b.file.name},
            )

    def test_inventory_excludes_files_from_other_companies(self):
        other_company = Company.objects.create(
            name="Other Inventory Company",
            created_by=self.owner,
            is_archived=True,
            archived_at=timezone.now(),
            archived_by=self.owner,
        )

        other_workspace = Workspace.objects.create(
            company=other_company,
            status=Workspace.Status.READY,
        )

        other_project = Project.objects.create(
            workspace=other_workspace,
            name="Other Company Project",
            created_by=self.owner,
        )

        company_file = self.create_project_file(
            filename="company_part.step",
        )

        other_file = self.create_project_file(
            project=other_project,
            filename="other_part.step",
        )

        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        create_company_storage_inventory(
            deletion_request=deletion_request,
        )

        inventory_keys = set(
            CompanyDeletionStorageObject.objects.filter(
                deletion_request=deletion_request,
            ).values_list("object_key", flat=True)
        )

        self.assertEqual(inventory_keys, {company_file.file.name})
        self.assertNotIn(other_file.file.name, inventory_keys)

    def test_inventory_excludes_empty_file_references(self):
        self.create_project_file(filename="valid_part.step")

        ProjectFile.objects.create(
            project=self.project,
            uploaded_by=self.owner,
            original_name="empty_part.step",
            file="",
        )

        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        result = create_company_storage_inventory(
            deletion_request=deletion_request,
        )

        self.assertEqual(result["created_count"], 1)
        self.assertEqual(result["total_count"], 1)

    def test_running_inventory_twice_does_not_create_duplicates(self):
        self.create_project_file(filename="part.step")

        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        first_result = create_company_storage_inventory(
            deletion_request=deletion_request,
        )

        second_result = create_company_storage_inventory(
            deletion_request=deletion_request,
        )

        self.assertEqual(first_result["created_count"], 1)
        self.assertEqual(second_result["created_count"], 0)
        self.assertEqual(second_result["existing_count"], 1)

        self.assertEqual(
            CompanyDeletionStorageObject.objects.filter(
                deletion_request=deletion_request,
            ).count(),
            1,
        )

    def test_inventory_does_not_delete_project_files(self):
        project_file = self.create_project_file(
            filename="preserved_part.step",
        )

        original_key = project_file.file.name

        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        create_company_storage_inventory(
            deletion_request=deletion_request,
        )

        project_file.refresh_from_db()

        self.assertTrue(
            ProjectFile.objects.filter(pk=project_file.pk).exists()
        )
        self.assertEqual(project_file.file.name, original_key)

        inventory_object = CompanyDeletionStorageObject.objects.get(
            deletion_request=deletion_request,
            object_key=original_key,
        )

        self.assertEqual(
            inventory_object.status,
            CompanyDeletionStorageObject.Status.PENDING,
        )

    def create_storage_object(self):
        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        storage_object = CompanyDeletionStorageObject.objects.create(
            deletion_request=deletion_request,
            storage_alias="default",
            bucket_name="openplm-files",
            object_key="projects/test/files/part.step",
        )

        return storage_object

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_storage_object_is_deleted_successfully(self, mock_storages):
        storage_object = self.create_storage_object()

        mock_storage = Mock()
        mock_storage.bucket_name = "openplm-files"
        mock_storages.__getitem__.return_value = mock_storage

        result = delete_company_storage_object(
            storage_object_id=storage_object.id,
        )

        storage_object.refresh_from_db()

        mock_storage.delete.assert_called_once_with(
            storage_object.object_key
        )

        self.assertEqual(result["status"], "deleted")
        self.assertEqual(
            storage_object.status,
            CompanyDeletionStorageObject.Status.DELETED,
        )
        self.assertEqual(storage_object.attempt_count, 1)
        self.assertIsNotNone(storage_object.deleted_at)
        self.assertEqual(storage_object.last_error, "")

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_failed_storage_deletion_can_be_retried(self, mock_storages):
        storage_object = self.create_storage_object()

        mock_storage = Mock()
        mock_storage.bucket_name = "openplm-files"
        mock_storage.delete.side_effect = [
            RuntimeError("Temporary MinIO error"),
            None,
        ]
        mock_storages.__getitem__.return_value = mock_storage

        first_result = delete_company_storage_object(
            storage_object_id=storage_object.id,
        )

        storage_object.refresh_from_db()

        self.assertEqual(first_result["status"], "failed")
        self.assertEqual(
            storage_object.status,
            CompanyDeletionStorageObject.Status.FAILED,
        )
        self.assertEqual(storage_object.attempt_count, 1)
        self.assertEqual(
            storage_object.last_error,
            "Temporary MinIO error",
        )

        second_result = delete_company_storage_object(
            storage_object_id=storage_object.id,
        )

        storage_object.refresh_from_db()

        self.assertEqual(second_result["status"], "deleted")
        self.assertEqual(
            storage_object.status,
            CompanyDeletionStorageObject.Status.DELETED,
        )
        self.assertEqual(storage_object.attempt_count, 2)
        self.assertEqual(storage_object.last_error, "")

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_bucket_mismatch_prevents_storage_deletion(
            self,
            mock_storages,
    ):
        storage_object = self.create_storage_object()

        mock_storage = Mock()
        mock_storage.bucket_name = "different-bucket"
        mock_storages.__getitem__.return_value = mock_storage

        result = delete_company_storage_object(
            storage_object_id=storage_object.id,
        )

        storage_object.refresh_from_db()

        mock_storage.delete.assert_not_called()

        self.assertEqual(result["status"], "failed")
        self.assertEqual(
            storage_object.status,
            CompanyDeletionStorageObject.Status.FAILED,
        )
        self.assertEqual(storage_object.attempt_count, 1)
        self.assertIn("bucket", storage_object.last_error.lower())

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_already_deleted_storage_object_is_skipped(
            self,
            mock_storages,
    ):
        storage_object = self.create_storage_object()

        storage_object.status = (
            CompanyDeletionStorageObject.Status.DELETED
        )
        storage_object.deleted_at = timezone.now()
        storage_object.save(
            update_fields=["status", "deleted_at"]
        )

        result = delete_company_storage_object(
            storage_object_id=storage_object.id,
        )

        mock_storages.__getitem__.assert_not_called()

        storage_object.refresh_from_db()

        self.assertEqual(result["status"], "deleted")
        self.assertTrue(result["already_deleted"])
        self.assertEqual(storage_object.attempt_count, 0)

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_batch_cleanup_deletes_all_pending_objects(
            self,
            mock_storages,
    ):
        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        objects = [
            CompanyDeletionStorageObject.objects.create(
                deletion_request=deletion_request,
                storage_alias="default",
                bucket_name="openplm-files",
                object_key=f"projects/test/files/part_{i}.step",
            )
            for i in range(3)
        ]

        mock_storage = Mock()
        mock_storage.bucket_name = "openplm-files"
        mock_storages.__getitem__.return_value = mock_storage

        result = delete_company_storage_objects(
            deletion_request=deletion_request,
        )

        self.assertEqual(result["total"], 3)
        self.assertEqual(result["deleted"], 3)
        self.assertEqual(result["failed"], 0)

        for storage_object in objects:
            storage_object.refresh_from_db()
            self.assertEqual(
                storage_object.status,
                CompanyDeletionStorageObject.Status.DELETED,
            )

        self.assertEqual(mock_storage.delete.call_count, 3)

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_batch_cleanup_continues_after_individual_failure(
            self,
            mock_storages,
    ):
        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        for i in range(3):
            CompanyDeletionStorageObject.objects.create(
                deletion_request=deletion_request,
                storage_alias="default",
                bucket_name="openplm-files",
                object_key=f"projects/test/files/part_{i}.step",
            )

        mock_storage = Mock()
        mock_storage.bucket_name = "openplm-files"
        mock_storage.delete.side_effect = [
            None,
            RuntimeError("Temporary MinIO error"),
            None,
        ]
        mock_storages.__getitem__.return_value = mock_storage

        result = delete_company_storage_objects(
            deletion_request=deletion_request,
        )

        self.assertEqual(result["total"], 3)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(result["failed"], 1)

        self.assertEqual(mock_storage.delete.call_count, 3)

    @patch(
        "apps.companies.services.company_storage_cleanup.storages"
    )
    def test_batch_cleanup_can_retry_failed_objects(
            self,
            mock_storages,
    ):
        deletion_request = request_company_deletion(
            company_id=self.company.id,
            user=self.owner,
        )

        storage_object = CompanyDeletionStorageObject.objects.create(
            deletion_request=deletion_request,
            storage_alias="default",
            bucket_name="openplm-files",
            object_key="projects/test/files/retry.step",
            status=CompanyDeletionStorageObject.Status.FAILED,
        )

        mock_storage = Mock()
        mock_storage.bucket_name = "openplm-files"
        mock_storages.__getitem__.return_value = mock_storage

        result = delete_company_storage_objects(
            deletion_request=deletion_request,
        )

        storage_object.refresh_from_db()

        self.assertEqual(result["total"], 1)
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["failed"], 0)

        self.assertEqual(
            storage_object.status,
            CompanyDeletionStorageObject.Status.DELETED,
        )
