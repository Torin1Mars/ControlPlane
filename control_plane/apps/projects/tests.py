import json
from pathlib import Path

from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import default_storage
from django.core.management import call_command

from ..metadata.models import MetadataTemplate, MetadataField

from ..accounts.models import User
from ..companies.models import Company, CompanyMembership
from ..workspaces.models import Workspace
from ..projects.models import (
    Project,
    ProjectFolder,
    ProjectFile,
    ProjectFolderTemplate,
    ProjectFolderTemplateItem,
)

from unittest.mock import patch
from ..audit.models import AuditEvent


class ProjectAPITests(APITestCase):

    def setUp(self):
        # Company A and its owner
        self.user_a = User.objects.create_user(
            email="owner_a@example.com",
            name="Owner A",
            password="TestPassword123!",
        )

        self.company_a = Company.objects.create(
            name="Engineering A",
            created_by=self.user_a,
        )

        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.user_a,
            role=CompanyMembership.Role.OWNER,
        )

        self.workspace_a = Workspace.objects.create(
            company=self.company_a,
            status=Workspace.Status.READY,
        )

        # Company B and its owner
        self.user_b = User.objects.create_user(
            email="owner_b@example.com",
            name="Owner B",
            password="TestPassword123!",
        )

        self.company_b = Company.objects.create(
            name="Engineering B",
            created_by=self.user_b,
        )

        CompanyMembership.objects.create(
            company=self.company_b,
            user=self.user_b,
            role=CompanyMembership.Role.OWNER,
        )

        self.workspace_b = Workspace.objects.create(
            company=self.company_b,
            status=Workspace.Status.READY,
        )

        self.list_url = reverse("project-list-create")

    def create_project(self, workspace, user, name="Test Project"):
        return Project.objects.create(
            workspace=workspace,
            created_by=user,
            name=name,
            description="Test project description",
        )

    def test_authenticated_user_can_list_own_projects(self):
        self.create_project(self.workspace_a, self.user_a)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

    def test_user_cannot_list_another_company_projects(self):
        self.create_project(self.workspace_b, self.user_b)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 0)

    def test_user_can_create_project_in_own_workspace(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_a.id),
                "name": "New Engineering Project",
                "description": "New project description",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        project = Project.objects.get(name="New Engineering Project")

        self.assertEqual(project.workspace, self.workspace_a)
        self.assertEqual(project.created_by, self.user_a)


    def create_template_with_hierarchy(self, company=None):
        template = ProjectFolderTemplate.objects.create(
            company=company or self.company_a,
            name="Mechanical Engineering",
            created_by=self.user_a,
        )

        cad = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="CAD",
            position=1,
        )

        ProjectFolderTemplateItem.objects.create(
            template=template,
            parent=cad,
            name="Assemblies",
            position=1,
        )

        ProjectFolderTemplateItem.objects.create(
            template=template,
            parent=cad,
            name="Parts",
            position=2,
        )

        ProjectFolderTemplateItem.objects.create(
            template=template,
            name="Documents",
            position=2,
        )

        return template

    def test_project_without_template_has_no_folders(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_a.id),
                "name": "Empty Project",
                "description": "Project without a template",
                "folder_template": None,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        project = Project.objects.get(name="Empty Project")

        self.assertEqual(
            ProjectFolder.objects.filter(project=project).count(),
            0,
        )

    def test_project_creation_copies_template_hierarchy(self):
        template = self.create_template_with_hierarchy()

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_a.id),
                "name": "Template Project",
                "folder_template": str(template.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        project = Project.objects.get(name="Template Project")

        folders = ProjectFolder.objects.filter(project=project)

        self.assertEqual(folders.count(), 4)

        cad = folders.get(name="CAD")
        documents = folders.get(name="Documents")

        self.assertIsNone(cad.parent)
        self.assertIsNone(documents.parent)

        self.assertTrue(
            folders.filter(
                name="Assemblies",
                parent=cad,
            ).exists()
        )

        self.assertTrue(
            folders.filter(
                name="Parts",
                parent=cad,
            ).exists()
        )

        for folder in folders:
            self.assertEqual(folder.created_by, self.user_a)

    def test_copied_folders_belong_to_new_project(self):
        template = self.create_template_with_hierarchy()

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_a.id),
                "name": "Independent Project",
                "folder_template": str(template.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        project = Project.objects.get(name="Independent Project")

        copied_folders = ProjectFolder.objects.filter(
            project=project
        )

        self.assertEqual(copied_folders.count(), 4)

        self.assertFalse(
            ProjectFolder.objects.filter(
                project=project,
                pk__in=template.items.values_list("id", flat=True),
            ).exists()
        )

        # Deleting the original template must not affect copied folders.
        template.delete()

        self.assertEqual(
            ProjectFolder.objects.filter(project=project).count(),
            4,
        )

    def test_user_cannot_apply_another_company_template(self):
        template = self.create_template_with_hierarchy(
            company=self.company_b,
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_a.id),
                "name": "Unauthorized Template Project",
                "folder_template": str(template.id),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            Project.objects.filter(
                name="Unauthorized Template Project"
            ).exists()
        )

    def test_failed_folder_copy_rolls_back_project_and_audit_event(self):
        template = self.create_template_with_hierarchy()

        self.client.force_authenticate(user=self.user_a)

        with patch(
                "apps.projects.models.ProjectFolder.objects.create",
                side_effect=RuntimeError("Simulated folder creation failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    self.list_url,
                    {
                        "workspace": str(self.workspace_a.id),
                        "name": "Rollback Project",
                        "folder_template": str(template.id),
                    },
                    format="json",
                )

        self.assertFalse(
            Project.objects.filter(name="Rollback Project").exists()
        )

        self.assertFalse(
            AuditEvent.objects.filter(
                event_type="project.created",
                metadata__project_name="Rollback Project",
            ).exists()
        )


    def test_user_cannot_create_project_in_another_company_workspace(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_b.id),
                "name": "Unauthorized Project",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(
            Project.objects.filter(name="Unauthorized Project").exists()
        )

    def test_user_can_retrieve_own_project(self):
        project = self.create_project(self.workspace_a, self.user_a)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            reverse("project-detail", kwargs={"pk": project.id})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], project.name)

    def test_user_cannot_retrieve_another_company_project(self):
        project = self.create_project(self.workspace_b, self.user_b)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            reverse("project-detail", kwargs={"pk": project.id})
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_user_can_update_own_project(self):
        project = self.create_project(self.workspace_a, self.user_a)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            reverse("project-detail", kwargs={"pk": project.id}),
            {"name": "Updated Project"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        project.refresh_from_db()
        self.assertEqual(project.name, "Updated Project")

    def test_user_cannot_update_another_company_project(self):
        project = self.create_project(self.workspace_b, self.user_b)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            reverse("project-detail", kwargs={"pk": project.id}),
            {"name": "Unauthorized Update"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        project.refresh_from_db()
        self.assertEqual(project.name, "Test Project")

    def test_user_cannot_change_project_workspace(self):
        project = self.create_project(self.workspace_a, self.user_a)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            reverse("project-detail", kwargs={"pk": project.id}),
            {"workspace": str(self.workspace_b.id)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        project.refresh_from_db()
        self.assertEqual(project.workspace, self.workspace_a)

    def test_user_can_delete_own_project(self):
        project = self.create_project(self.workspace_a, self.user_a)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.delete(
            reverse("project-detail", kwargs={"pk": project.id})
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Project.objects.filter(pk=project.id).exists())

    def test_user_cannot_delete_another_company_project(self):
        project = self.create_project(self.workspace_b, self.user_b)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.delete(
            reverse("project-detail", kwargs={"pk": project.id})
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Project.objects.filter(pk=project.id).exists())

    def test_duplicate_project_name_is_rejected_in_same_workspace(self):
        self.create_project(self.workspace_a, self.user_a)

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_a.id),
                "name": "Test Project",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_same_project_name_is_allowed_in_different_workspaces(self):
        self.create_project(self.workspace_a, self.user_a, "Shared Name")

        self.client.force_authenticate(user=self.user_b)

        response = self.client.post(
            self.list_url,
            {
                "workspace": str(self.workspace_b.id),
                "name": "Shared Name",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_unauthenticated_user_cannot_list_projects(self):
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class ProjectFileAPITests(APITestCase):

    def setUp(self):
        call_command("seed_metadata_templates", verbosity=0)

        self.user_a = User.objects.create_user(
            email="file_owner_a@example.com",
            name="File Owner A",
            password="TestPassword123!",
        )

        self.company_a = Company.objects.create(
            name="File Company A",
            created_by=self.user_a,
        )

        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.user_a,
            role=CompanyMembership.Role.OWNER,
        )

        self.workspace_a = Workspace.objects.create(
            company=self.company_a,
            status=Workspace.Status.READY,
        )

        self.project_a = Project.objects.create(
            workspace=self.workspace_a,
            created_by=self.user_a,
            name="Project A",
        )

        self.user_b = User.objects.create_user(
            email="file_owner_b@example.com",
            name="File Owner B",
            password="TestPassword123!",
        )

        self.company_b = Company.objects.create(
            name="File Company B",
            created_by=self.user_b,
        )

        CompanyMembership.objects.create(
            company=self.company_b,
            user=self.user_b,
            role=CompanyMembership.Role.OWNER,
        )

        self.workspace_b = Workspace.objects.create(
            company=self.company_b,
            status=Workspace.Status.READY,
        )

        self.project_b = Project.objects.create(
            workspace=self.workspace_b,
            created_by=self.user_b,
            name="Project B",
        )

        self.url_a = reverse(
            "project-file-list-create",
            kwargs={"project_id": self.project_a.id},
        )

        self.url_b = reverse(
            "project-file-list-create",
            kwargs={"project_id": self.project_b.id},
        )

        self.uploaded_storage_names = []

    def tearDown(self):
        for name in self.uploaded_storage_names:
            default_storage.delete(name)

    def make_file(self, name="assembly.step"):
        return SimpleUploadedFile(
            name,
            b"Test CAD file content",
            content_type="application/octet-stream",
        )

    def make_upload_data(self, filename="assembly.step", uploaded_file=None, **extra):
        extension = Path(filename).suffix.lower()

        if extension in {".step", ".stp"}:
            metadata_values = {
                "part_number": "TEST-001",
                "name": Path(filename).stem,
            }

        elif extension == ".pdf":
            metadata_values = {
                "document_number": "DOC-001",
                "title": Path(filename).stem,
            }

        elif extension in {
            ".doc", ".docx", ".xls", ".xlsx",
            ".ppt", ".pptx", ".odt", ".ods", ".odp",
        }:
            metadata_values = {
                "title": Path(filename).stem,
            }

        else:
            metadata_values = {
                "name": Path(filename).stem,
            }

        return {
            "file": uploaded_file or self.make_file(filename),
            "metadata_values": json.dumps(metadata_values),
            **extra,
        }

    def create_company_metadata_template(self, name, extensions, fields):
        template = MetadataTemplate.objects.create(
            company=self.company_a,
            name=name,
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=extensions,
        )

        for field_data in fields:
            MetadataField.objects.create(
                template=template,
                **field_data,
            )

        return template

    def create_folder(self, project, user, name, parent=None):
        return ProjectFolder.objects.create(
            project=project,
            created_by=user,
            name=name,
            parent=parent,
        )

    def file_detail_url(self, project, file_record):
        return reverse(
            "project-file-detail",
            kwargs={"project_id": project.id, "file_id": file_record.id},
        )

    def upload_test_file(self, project_url, filename):
        response = self.client.post(
            project_url,
            self.make_upload_data(filename),
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        file_record = ProjectFile.objects.get(id=response.data["id"])
        self.uploaded_storage_names.append(file_record.file.name)

        return file_record

    def bulk_move_url(self, project):
        return reverse(
            "project-file-bulk-move",
            kwargs={"project_id": project.id},
        )

    def test_authenticated_user_can_upload_file(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            self.make_upload_data(),
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        file_record = ProjectFile.objects.get(
            project=self.project_a
        )

        self.uploaded_storage_names.append(file_record.file.name)

        self.assertEqual(file_record.uploaded_by, self.user_a)
        self.assertEqual(file_record.original_name, "assembly.step")
        self.assertEqual(file_record.file_size, len(b"Test CAD file content"))
        self.assertEqual(file_record.file_type, "step")
        self.assertIsNone(file_record.folder)
        self.assertIsNotNone(file_record.metadata_record_id)
        self.assertEqual(
            file_record.metadata_record.values["part_number"],
            "TEST-001",
        )
        self.assertEqual(
            file_record.metadata_record.values["name"],
            "assembly",
        )
        self.assertTrue(default_storage.exists(file_record.file.name))

    def test_upload_without_required_metadata_is_rejected(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {"file": self.make_file()},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
            response.data,
        )
        self.assertFalse(
            ProjectFile.objects.filter(project=self.project_a).exists()
        )

    def test_authenticated_user_can_list_own_project_files(self):
        self.client.force_authenticate(user=self.user_a)

        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data(),
            format="multipart",
        )

        self.assertEqual(
            upload_response.status_code,
            status.HTTP_201_CREATED,
        )

        file_record = ProjectFile.objects.get(project=self.project_a)
        self.uploaded_storage_names.append(file_record.file.name)

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["original_name"],
            "assembly.step",
        )

    def test_user_can_list_all_project_files_regardless_of_folder(self):
        folder = self.create_folder(
            self.project_a, self.user_a, "CAD"
        )

        self.client.force_authenticate(user=self.user_a)

        for file_data in (
                self.make_upload_data("root.step"),
                self.make_upload_data("cad.step", folder=str(folder.id)),
        ):
            response = self.client.post(
                self.url_a,
                file_data,
                format="multipart",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        records = ProjectFile.objects.filter(project=self.project_a)
        self.uploaded_storage_names.extend(
            records.values_list("file", flat=True)
        )

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

    def test_user_can_list_only_root_project_files(self):
        folder = self.create_folder(
            self.project_a, self.user_a, "CAD"
        )

        self.client.force_authenticate(user=self.user_a)

        for file_data in (
                self.make_upload_data("root.step"),
                self.make_upload_data("cad.step", folder=str(folder.id)),
        ):
            response = self.client.post(
                self.url_a,
                file_data,
                format="multipart",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        records = ProjectFile.objects.filter(project=self.project_a)
        self.uploaded_storage_names.extend(
            records.values_list("file", flat=True)
        )

        response = self.client.get(
            self.url_a,
            {"folder": "root"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["original_name"], "root.step")
        self.assertIsNone(response.data[0]["folder"])

    def test_user_can_filter_project_files_by_folder(self):
        folder_a = self.create_folder(
            self.project_a, self.user_a, "CAD"
        )
        folder_b = self.create_folder(
            self.project_a, self.user_a, "Documents"
        )

        self.client.force_authenticate(user=self.user_a)

        for file_data in (
                self.make_upload_data("assembly.step", folder=str(folder_a.id)),
                self.make_upload_data("drawing.pdf", folder=str(folder_b.id)),
        ):
            response = self.client.post(
                self.url_a,
                file_data,
                format="multipart",
            )
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        records = ProjectFile.objects.filter(project=self.project_a)
        self.uploaded_storage_names.extend(
            records.values_list("file", flat=True)
        )

        response = self.client.get(
            self.url_a,
            {"folder": str(folder_a.id)},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["original_name"], "assembly.step")
        self.assertEqual(response.data[0]["folder"], folder_a.id)

    def test_user_cannot_list_another_company_files(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_b)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_user_cannot_upload_to_another_company_project(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_b,
            self.make_upload_data(),
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.assertFalse(
            ProjectFile.objects.filter(project=self.project_b).exists()
        )

    def test_unauthenticated_user_cannot_upload(self):
        response = self.client.post(
            self.url_a,
            self.make_upload_data(),
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_upload_without_file_is_rejected(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {},
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_duplicate_original_filenames_are_stored_separately(self):
        self.client.force_authenticate(user=self.user_a)

        for _ in range(2):
            response = self.client.post(
                self.url_a,
                self.make_upload_data("assembly.step"),
                format="multipart",
            )

            self.assertEqual(
                response.status_code,
                status.HTTP_201_CREATED,
            )

        records = ProjectFile.objects.filter(project=self.project_a)

        self.assertEqual(records.count(), 2)
        self.assertEqual(
            records.values("original_name").distinct().count(),
            1,
        )

        for record in records:
            self.uploaded_storage_names.append(record.file.name)

        self.assertEqual(
            records.values("file").distinct().count(),
            2,
        )

    def test_authenticated_user_can_download_own_project_file(self):
        self.client.force_authenticate(user=self.user_a)

        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data("assembly.step"),
            format="multipart",
        )

        self.assertEqual(
            upload_response.status_code,
            status.HTTP_201_CREATED,
        )

        file_record = ProjectFile.objects.get(
            project=self.project_a,
            original_name="assembly.step",
            uploaded_by=self.user_a,
        )

        self.uploaded_storage_names.append(file_record.file.name)

        download_url = reverse(
            "project-file-download",
            kwargs={
                "project_id": self.project_a.id,
                "file_id": file_record.id,
            },
        )

        response = self.client.get(download_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(
            "assembly.step",
            response["Content-Disposition"],
        )

        downloaded_content = b"".join(response.streaming_content)
        #response.close()

        self.assertEqual(
            downloaded_content,
            b"Test CAD file content",
        )

    def test_user_cannot_download_another_company_file(self):
        self.client.force_authenticate(user=self.user_b)

        upload_response = self.client.post(
            self.url_b,
            self.make_upload_data("private.step"),
            format="multipart",
        )

        self.assertEqual(
            upload_response.status_code,
            status.HTTP_201_CREATED,
        )

        file_record = ProjectFile.objects.get(project=self.project_b)
        self.uploaded_storage_names.append(file_record.file.name)

        download_url = reverse(
            "project-file-download",
            kwargs={
                "project_id": self.project_b.id,
                "file_id": file_record.id,
            },
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(download_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_unauthenticated_user_cannot_download_file(self):
        self.client.force_authenticate(user=self.user_a)

        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data(),
            format="multipart",
        )

        self.assertEqual(
            upload_response.status_code,
            status.HTTP_201_CREATED,
        )

        file_record = ProjectFile.objects.get(project=self.project_a)
        self.uploaded_storage_names.append(file_record.file.name)

        download_url = reverse(
            "project-file-download",
            kwargs={
                "project_id": self.project_a.id,
                "file_id": file_record.id,
            },
        )

        self.client.force_authenticate(user=None)

        response = self.client.get(download_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_authenticated_user_can_delete_own_project_file(self):
        self.client.force_authenticate(user=self.user_a)

        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data("assembly.step"),
            format="multipart",
        )

        self.assertEqual(upload_response.status_code, 201)

        file_record = ProjectFile.objects.get(
            project=self.project_a,
            original_name="assembly.step",
        )

        storage_name = file_record.file.name
        self.uploaded_storage_names.append(storage_name)

        self.assertTrue(default_storage.exists(storage_name))

        delete_url = reverse(
            "project-file-detail",
            kwargs={
                "project_id": self.project_a.id,
                "file_id": file_record.id,
            },
        )

        response = self.client.delete(delete_url)

        self.assertEqual(response.status_code, 204)

        self.assertFalse(
            ProjectFile.objects.filter(pk=file_record.id).exists()
        )

        self.assertFalse(default_storage.exists(storage_name))

    def test_user_cannot_delete_another_company_file(self):
        self.client.force_authenticate(user=self.user_b)

        upload_response = self.client.post(
            self.url_b,
            self.make_upload_data("private.step"),
            format="multipart",
        )

        self.assertEqual(upload_response.status_code, 201)

        file_record = ProjectFile.objects.get(
            project=self.project_b,
            original_name="private.step",
        )

        storage_name = file_record.file.name
        self.uploaded_storage_names.append(storage_name)

        self.client.force_authenticate(user=self.user_a)

        delete_url = reverse(
            "project-file-detail",
            kwargs={
                "project_id": self.project_b.id,
                "file_id": file_record.id,
            },
        )

        response = self.client.delete(delete_url)

        self.assertEqual(response.status_code, 404)

        self.assertTrue(
            ProjectFile.objects.filter(pk=file_record.id).exists()
        )
        self.assertTrue(default_storage.exists(storage_name))


    def test_unauthenticated_user_cannot_delete_file(self):
        self.client.force_authenticate(user=self.user_a)

        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data("assembly.step"),
            format="multipart",
        )

        self.assertEqual(upload_response.status_code, 201)

        file_record = ProjectFile.objects.get(
            project=self.project_a,
            original_name="assembly.step",
        )

        storage_name = file_record.file.name
        self.uploaded_storage_names.append(storage_name)

        self.client.force_authenticate(user=None)

        delete_url = reverse(
            "project-file-detail",
            kwargs={
                "project_id": self.project_a.id,
                "file_id": file_record.id,
            },
        )

        response = self.client.delete(delete_url)

        self.assertEqual(response.status_code, 401)

        self.assertTrue(
            ProjectFile.objects.filter(pk=file_record.id).exists()
        )
        self.assertTrue(default_storage.exists(storage_name))


    def test_company_template_overrides_system_template_during_upload(self):
        self.client.force_authenticate(user=self.user_a)

        company_template = self.create_company_metadata_template(
            name="Company CAD Template",
            extensions=["step"],
            fields=[
                {
                    "key": "company_part_number",
                    "label": "Company Part Number",
                    "field_type": MetadataField.FieldType.TEXT,
                    "is_required": True,
                },
            ],
        )

        response = self.client.post(
            self.url_a,
            {
                "file": self.make_file("company_part.step"),
                "metadata_values": json.dumps({
                    "company_part_number": "ACME-001",
                }),
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        file_record = ProjectFile.objects.get(pk=response.data["id"])
        self.uploaded_storage_names.append(file_record.file.name)

        self.assertEqual(
            file_record.metadata_record.template,
            company_template,
        )

        self.assertEqual(
            file_record.metadata_record.values,
            {"company_part_number": "ACME-001"},
        )


    def test_pdf_upload_selects_system_pdf_template(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            self.make_upload_data("drawing.pdf"),
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        file_record = ProjectFile.objects.get(pk=response.data["id"])
        self.uploaded_storage_names.append(file_record.file.name)

        self.assertEqual(
            file_record.metadata_record.template.name,
            "PDF / Technical Drawing",
        )

        self.assertEqual(
            file_record.metadata_record.values["document_number"],
            "DOC-001",
        )


    def test_unknown_extension_uses_general_files_template(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            self.make_upload_data("preview.png"),
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        file_record = ProjectFile.objects.get(pk=response.data["id"])
        self.uploaded_storage_names.append(file_record.file.name)

        self.assertEqual(
            file_record.metadata_record.template.name,
            "General Files",
        )


    def test_explicit_company_template_is_used_during_upload(self):
        self.client.force_authenticate(user=self.user_a)

        company_template = self.create_company_metadata_template(
            name="Explicit CAD Template",
            extensions=["custom"],
            fields=[
                {
                    "key": "internal_code",
                    "label": "Internal Code",
                    "field_type": MetadataField.FieldType.TEXT,
                    "is_required": True,
                },
            ],
        )

        response = self.client.post(
            self.url_a,
            {
                "file": self.make_file("special.step"),
                "metadata_template_id": str(company_template.id),
                "metadata_values": json.dumps({
                    "internal_code": "INT-100",
                }),
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data,
        )

        file_record = ProjectFile.objects.get(pk=response.data["id"])
        self.uploaded_storage_names.append(file_record.file.name)

        self.assertEqual(
            file_record.metadata_record.template,
            company_template,
        )

        self.assertEqual(
            file_record.metadata_record.values["internal_code"],
            "INT-100",
        )

    def test_foreign_company_template_is_rejected_during_upload(self):
        self.client.force_authenticate(user=self.user_a)

        foreign_template = MetadataTemplate.objects.create(
            company=self.company_b,
            name="Foreign CAD Template",
            target_type=MetadataTemplate.TargetType.FILE,
            file_extensions=["step"],
        )

        MetadataField.objects.create(
            template=foreign_template,
            key="foreign_part_number",
            label="Foreign Part Number",
            field_type=MetadataField.FieldType.TEXT,
            is_required=True,
        )

        response = self.client.post(
            self.url_a,
            {
                "file": self.make_file("foreign_part.step"),
                "metadata_template_id": str(foreign_template.id),
                "metadata_values": json.dumps({
                    "foreign_part_number": "FOREIGN-001",
                }),
            },
            format="multipart",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
            response.data,
        )

        self.assertFalse(
            ProjectFile.objects.filter(
                project=self.project_a,
            ).exists()
        )

    def test_authenticated_user_can_upload_file_into_folder(self):
        folder = self.create_folder(self.project_a, self.user_a, "CAD")
        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(
            self.url_a,
            self.make_upload_data(folder=str(folder.id)),
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        file_record = ProjectFile.objects.get(project=self.project_a)
        self.uploaded_storage_names.append(file_record.file.name)
        self.assertEqual(file_record.folder, folder)
        self.assertTrue(default_storage.exists(file_record.file.name))

    def test_user_cannot_upload_file_into_another_projects_folder(self):
        foreign_folder = self.create_folder(self.project_b, self.user_b, "Private CAD")
        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(
            self.url_a,
            self.make_upload_data(folder=str(foreign_folder.id)),
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(ProjectFile.objects.filter(project=self.project_a).exists())

    def test_authenticated_user_can_move_file_to_another_folder(self):
        source = self.create_folder(self.project_a, self.user_a, "Incoming")
        destination = self.create_folder(self.project_a, self.user_a, "Approved")
        self.client.force_authenticate(user=self.user_a)
        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data(folder=str(source.id)),
            format="multipart",
        )
        self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
        file_record = ProjectFile.objects.get(project=self.project_a)
        storage_name_before = file_record.file.name
        self.uploaded_storage_names.append(storage_name_before)
        with default_storage.open(storage_name_before, "rb") as stored:
            content_before = stored.read()
        response = self.client.patch(
            self.file_detail_url(self.project_a, file_record),
            {"folder": str(destination.id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        file_record.refresh_from_db()
        self.assertEqual(file_record.folder, destination)
        self.assertEqual(file_record.file.name, storage_name_before)
        with default_storage.open(file_record.file.name, "rb") as stored:
            self.assertEqual(stored.read(), content_before)

    def test_authenticated_user_can_move_file_to_project_root(self):
        folder = self.create_folder(self.project_a, self.user_a, "CAD")
        self.client.force_authenticate(user=self.user_a)
        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data(folder=str(folder.id)),
            format="multipart",
        )
        self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
        file_record = ProjectFile.objects.get(project=self.project_a)
        self.uploaded_storage_names.append(file_record.file.name)
        response = self.client.patch(
            self.file_detail_url(self.project_a, file_record),
            {"folder": None},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        file_record.refresh_from_db()
        self.assertIsNone(file_record.folder)

    def test_user_cannot_move_file_into_another_projects_folder(self):
        foreign_folder = self.create_folder(self.project_b, self.user_b, "Private CAD")
        self.client.force_authenticate(user=self.user_a)
        upload_response = self.client.post(
            self.url_a, self.make_upload_data(), format="multipart"
        )
        self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
        file_record = ProjectFile.objects.get(project=self.project_a)
        self.uploaded_storage_names.append(file_record.file.name)
        response = self.client.patch(
            self.file_detail_url(self.project_a, file_record),
            {"folder": str(foreign_folder.id)},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        file_record.refresh_from_db()
        self.assertIsNone(file_record.folder)

    def test_user_cannot_update_another_company_file(self):
        self.client.force_authenticate(user=self.user_b)
        upload_response = self.client.post(
            self.url_b, self.make_upload_data("private.step"), format="multipart"
        )
        self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
        file_record = ProjectFile.objects.get(project=self.project_b)
        self.uploaded_storage_names.append(file_record.file.name)
        self.client.force_authenticate(user=self.user_a)
        response = self.client.patch(
            self.file_detail_url(self.project_b, file_record),
            {"folder": None},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unauthenticated_user_cannot_update_file(self):
        self.client.force_authenticate(user=self.user_a)
        upload_response = self.client.post(
            self.url_a, self.make_upload_data(), format="multipart"
        )
        self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
        file_record = ProjectFile.objects.get(project=self.project_a)
        self.uploaded_storage_names.append(file_record.file.name)
        self.client.force_authenticate(user=None)
        response = self.client.patch(
            self.file_detail_url(self.project_a, file_record),
            {"folder": None},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


    def test_user_can_bulk_move_files_into_folder(self):
        self.client.force_authenticate(user=self.user_a)

        folder = self.create_folder(
            self.project_a,
            self.user_a,
            "Assemblies",
        )

        file_a = self.upload_test_file(self.url_a, "part_a.step")
        file_b = self.upload_test_file(self.url_a, "part_b.step")

        response = self.client.post(
            self.bulk_move_url(self.project_a),
            {
                "file_ids": [str(file_a.id), str(file_b.id)],
                "folder": str(folder.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["moved_count"], 2)
        self.assertEqual(
            set(response.data["file_ids"]),
            {str(file_a.id), str(file_b.id)},
        )

        file_a.refresh_from_db()
        file_b.refresh_from_db()

        self.assertEqual(file_a.folder, folder)
        self.assertEqual(file_b.folder, folder)


    def test_user_can_bulk_move_files_to_project_root(self):
        self.client.force_authenticate(user=self.user_a)

        folder = self.create_folder(
            self.project_a,
            self.user_a,
            "Temporary",
        )

        file_a = self.upload_test_file(self.url_a, "part_a.step")
        file_b = self.upload_test_file(self.url_a, "part_b.step")

        file_a.folder = folder
        file_b.folder = folder

        file_a.save(update_fields=["folder"])
        file_b.save(update_fields=["folder"])

        response = self.client.post(
            self.bulk_move_url(self.project_a),
            {
                "file_ids": [str(file_a.id), str(file_b.id)],
                "folder": None,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["moved_count"], 2)

        file_a.refresh_from_db()
        file_b.refresh_from_db()

        self.assertIsNone(file_a.folder)
        self.assertIsNone(file_b.folder)


    def test_user_cannot_bulk_move_files_into_another_projects_folder(self):
        self.client.force_authenticate(user=self.user_a)

        file_a = self.upload_test_file(self.url_a, "part_a.step")

        foreign_folder = self.create_folder(
            self.project_b,
            self.user_b,
            "Foreign folder",
        )

        response = self.client.post(
            self.bulk_move_url(self.project_a),
            {
                "file_ids": [str(file_a.id)],
                "folder": str(foreign_folder.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        file_a.refresh_from_db()
        self.assertIsNone(file_a.folder)


    def test_bulk_move_rejects_files_from_another_project_without_partial_move(self):
        self.client.force_authenticate(user=self.user_a)

        folder = self.create_folder(
            self.project_a,
            self.user_a,
            "Assemblies",
        )

        own_file = self.upload_test_file(self.url_a, "own_part.step")

        self.client.force_authenticate(user=self.user_b)
        foreign_file = self.upload_test_file(self.url_b, "foreign_part.step")

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.bulk_move_url(self.project_a),
            {
                "file_ids": [
                    str(own_file.id),
                    str(foreign_file.id),
                ],
                "folder": str(folder.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        own_file.refresh_from_db()
        foreign_file.refresh_from_db()

        self.assertIsNone(own_file.folder)
        self.assertIsNone(foreign_file.folder)


    def test_bulk_move_preserves_silo_objects(self):
        self.client.force_authenticate(user=self.user_a)

        folder = self.create_folder(
            self.project_a,
            self.user_a,
            "Assemblies",
        )

        file_a = self.upload_test_file(self.url_a, "part_a.step")
        file_b = self.upload_test_file(self.url_a, "part_b.step")

        original_names = {
            file_a.id: file_a.file.name,
            file_b.id: file_b.file.name,
        }

        original_contents = {
            file_a.id: file_a.file.open("rb").read(),
            file_b.id: file_b.file.open("rb").read(),
        }

        response = self.client.post(
            self.bulk_move_url(self.project_a),
            {
                "file_ids": [str(file_a.id), str(file_b.id)],
                "folder": str(folder.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        for file_record in [file_a, file_b]:
            file_record.refresh_from_db()

            self.assertEqual(
                file_record.file.name,
                original_names[file_record.id],
            )

            with file_record.file.open("rb") as stored_file:
                self.assertEqual(
                    stored_file.read(),
                    original_contents[file_record.id],
                )


    def test_unauthenticated_user_cannot_bulk_move_files(self):
        self.client.force_authenticate(user=self.user_a)

        file_a = self.upload_test_file(self.url_a, "part_a.step")

        self.client.force_authenticate(user=None)

        response = self.client.post(
            self.bulk_move_url(self.project_a),
            {
                "file_ids": [str(file_a.id)],
                "folder": None,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        file_a.refresh_from_db()
        self.assertIsNone(file_a.folder)


    def test_user_can_filter_project_files_by_multiple_file_types(self):
        self.client.force_authenticate(user=self.user_a)
        self.upload_test_file(self.url_a, "assembly.step")
        self.upload_test_file(self.url_a, "drawing.pdf")
        self.upload_test_file(self.url_a, "preview.png")

        response = self.client.get(self.url_a, {"file_type": "step,pdf"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {item["file_type"] for item in response.data},
            {"step", "pdf"},
        )
        self.assertEqual(len(response.data), 2)

    def test_file_type_filter_accepts_extension_with_leading_dot_and_spaces(self):
        self.client.force_authenticate(user=self.user_a)
        self.upload_test_file(self.url_a, "assembly.step")
        self.upload_test_file(self.url_a, "drawing.pdf")

        response = self.client.get(self.url_a, {"file_type": " .STEP , pdf "})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 2)

    def test_file_type_filter_rejects_empty_value(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a, {"file_type": " , "})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("file_type", response.data)

    def test_user_can_filter_project_files_by_upload_date_range(self):
        from datetime import date, datetime, time, timezone

        self.client.force_authenticate(user=self.user_a)
        older = self.upload_test_file(self.url_a, "older.step")
        newer = self.upload_test_file(self.url_a, "newer.step")
        ProjectFile.objects.filter(pk=older.pk).update(
            created_at=datetime.combine(date(2026, 12, 1), time(10), tzinfo=timezone.utc)
        )
        ProjectFile.objects.filter(pk=newer.pk).update(
            created_at=datetime.combine(date(2026, 12, 20), time(10), tzinfo=timezone.utc)
        )

        response = self.client.get(
            self.url_a,
            {"date_from": "2026-12-10", "date_to": "2026-12-24"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["original_name"] for item in response.data], ["newer.step"])

    def test_date_filter_rejects_invalid_date(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a, {"date_from": "not-a-date"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("date_from", response.data)

    def test_date_filter_rejects_start_date_after_end_date(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(
            self.url_a,
            {"date_from": "2026-12-20", "date_to": "2026-12-01"},
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("date_to", response.data)

    def test_user_can_sort_project_files_by_name(self):
        self.client.force_authenticate(user=self.user_a)
        self.upload_test_file(self.url_a, "zeta.step")
        self.upload_test_file(self.url_a, "alpha.step")

        response = self.client.get(self.url_a, {"ordering": "name"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["original_name"] for item in response.data],
            ["alpha.step", "zeta.step"],
        )

    def test_user_can_sort_project_files_by_file_size(self):
        self.client.force_authenticate(user=self.user_a)
        small_upload = SimpleUploadedFile("small.step", b"x")
        large_upload = SimpleUploadedFile("large.step", b"x" * 100)
        small_response = self.client.post(
            self.url_a,
            self.make_upload_data("small.step", uploaded_file=small_upload),
            format="multipart",
        )
        large_response = self.client.post(
            self.url_a,
            self.make_upload_data("large.step", uploaded_file=large_upload),
            format="multipart",
        )
        self.assertEqual(small_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(large_response.status_code, status.HTTP_201_CREATED)
        for response in (small_response, large_response):
            record = ProjectFile.objects.get(pk=response.data["id"])
            self.uploaded_storage_names.append(record.file.name)

        response = self.client.get(self.url_a, {"ordering": "-file_size"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["original_name"] for item in response.data],
            ["large.step", "small.step"],
        )

    def test_unsupported_ordering_is_rejected(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a, {"ordering": "uploaded_by"})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("ordering", response.data)

    def test_file_filters_and_sorting_can_be_combined_with_folder_and_search(self):
        folder = self.create_folder(self.project_a, self.user_a, "CAD")
        self.client.force_authenticate(user=self.user_a)
        upload_response = self.client.post(
            self.url_a,
            self.make_upload_data("assembly.step", folder=str(folder.id)),
            format="multipart",
        )
        self.assertEqual(upload_response.status_code, status.HTTP_201_CREATED)
        record = ProjectFile.objects.get(pk=upload_response.data["id"])
        self.uploaded_storage_names.append(record.file.name)
        self.upload_test_file(self.url_a, "assembly.pdf")
        self.upload_test_file(self.url_a, "other.step")

        response = self.client.get(
            self.url_a,
            {
                "folder": str(folder.id),
                "search": "assembly",
                "file_type": "step,pdf",
                "ordering": "name",
            },
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["original_name"] for item in response.data["files"]],
            ["assembly.step"]
        )


class ProjectFolderAPITests(APITestCase):

    def folder_detail_url(self, folder):
        return reverse(
            "project-folder-detail",
            kwargs={
                "project_id": self.project_a.id,
                "folder_id": folder.id,
            },
        )

    def setUp(self):
        # Company A
        self.user_a = User.objects.create_user(
            email="folder_owner_a@example.com",
            name="Folder Owner A",
            password="TestPassword123!",
        )

        self.company_a = Company.objects.create(
            name="Folder Company A",
            created_by=self.user_a,
        )

        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.user_a,
            role=CompanyMembership.Role.OWNER,
        )

        self.workspace_a = Workspace.objects.create(
            company=self.company_a,
            status=Workspace.Status.READY,
        )

        self.project_a = Project.objects.create(
            workspace=self.workspace_a,
            created_by=self.user_a,
            name="Folder Project A",
        )

        # Company B
        self.user_b = User.objects.create_user(
            email="folder_owner_b@example.com",
            name="Folder Owner B",
            password="TestPassword123!",
        )

        self.company_b = Company.objects.create(
            name="Folder Company B",
            created_by=self.user_b,
        )

        CompanyMembership.objects.create(
            company=self.company_b,
            user=self.user_b,
            role=CompanyMembership.Role.OWNER,
        )

        self.workspace_b = Workspace.objects.create(
            company=self.company_b,
            status=Workspace.Status.READY,
        )

        self.project_b = Project.objects.create(
            workspace=self.workspace_b,
            created_by=self.user_b,
            name="Folder Project B",
        )

        self.url_a = reverse(
            "project-folder-list-create",
            kwargs={"project_id": self.project_a.id},
        )

        self.url_b = reverse(
            "project-folder-list-create",
            kwargs={"project_id": self.project_b.id},
        )

        self.uploaded_storage_names = []

    def tearDown(self):
        for name in self.uploaded_storage_names:
            default_storage.delete(name)

    def create_folder(self, project, user, name, parent=None):
        return ProjectFolder.objects.create(
            project=project,
            created_by=user,
            name=name,
            parent=parent,
        )

    def test_authenticated_user_can_create_root_folder(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {"name": "01_Design"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        folder = ProjectFolder.objects.get(name="01_Design")

        self.assertEqual(folder.project, self.project_a)
        self.assertEqual(folder.created_by, self.user_a)
        self.assertIsNone(folder.parent)

    def test_authenticated_user_can_create_nested_folder(self):
        parent = self.create_folder(
            self.project_a,
            self.user_a,
            "01_Design",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {
                "name": "Final Models",
                "parent": str(parent.id),
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        folder = ProjectFolder.objects.get(name="Final Models")

        self.assertEqual(folder.project, self.project_a)
        self.assertEqual(folder.parent, parent)

    def test_authenticated_user_can_list_own_project_folders(self):
        self.create_folder(
            self.project_a,
            self.user_a,
            "01_Design",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "01_Design")


    def test_folder_list_returns_only_root_folders(self):
        root = self.create_folder(
            self.project_a,
            self.user_a,
            "CAD",
        )

        child = self.create_folder(
            self.project_a,
            self.user_a,
            "Assemblies",
            parent=root,
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        # Only root folders should appear at the top level.
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["name"], "CAD")

        # The child must be nested inside its parent.
        children = response.data[0]["children"]

        self.assertEqual(len(children), 1)
        self.assertEqual(children[0]["name"], "Assemblies")
        self.assertEqual(children[0]["id"], str(child.id))

    def test_folder_list_returns_nested_hierarchy(self):
        cad = self.create_folder(
            self.project_a,
            self.user_a,
            "CAD",
        )

        assemblies = self.create_folder(
            self.project_a,
            self.user_a,
            "Assemblies",
            parent=cad,
        )

        engine = self.create_folder(
            self.project_a,
            self.user_a,
            "Engine",
            parent=assemblies,
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        # Root level
        cad_data = response.data[0]
        self.assertEqual(cad_data["name"], "CAD")

        # Second level
        self.assertEqual(len(cad_data["children"]), 1)

        assemblies_data = cad_data["children"][0]
        self.assertEqual(assemblies_data["name"], "Assemblies")
        self.assertEqual(
            assemblies_data["id"],
            str(assemblies.id),
        )

        # Third level
        self.assertEqual(len(assemblies_data["children"]), 1)

        engine_data = assemblies_data["children"][0]
        self.assertEqual(engine_data["name"], "Engine")
        self.assertEqual(engine_data["id"], str(engine.id))

    def test_folder_list_returns_empty_children_for_leaf_folders(self):
        self.create_folder(
            self.project_a,
            self.user_a,
            "Documents",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)

        self.assertEqual(
            response.data[0]["name"],
            "Documents",
        )

        self.assertEqual(
            response.data[0]["children"],
            [],
        )

    def test_folder_tree_does_not_include_other_projects_folders(self):
        self.create_folder(
            self.project_a,
            self.user_a,
            "My CAD",
        )

        self.create_folder(
            self.project_b,
            self.user_b,
            "Private CAD",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_a)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_names = [
            folder["name"]
            for folder in response.data
        ]

        self.assertIn("My CAD", returned_names)
        self.assertNotIn("Private CAD", returned_names)


    def test_user_cannot_list_another_company_folders(self):
        self.create_folder(
            self.project_b,
            self.user_b,
            "Private Folder",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.get(self.url_b)

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_user_cannot_create_folder_in_another_company_project(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_b,
            {"name": "Unauthorized Folder"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.assertFalse(
            ProjectFolder.objects.filter(
                name="Unauthorized Folder"
            ).exists()
        )

    def test_unauthenticated_user_cannot_create_folder(self):
        response = self.client.post(
            self.url_a,
            {"name": "Unauthorized Folder"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_unauthenticated_user_cannot_list_folders(self):
        response = self.client.get(self.url_a)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_user_cannot_use_parent_from_another_project(self):
        foreign_parent = self.create_folder(
            self.project_b,
            self.user_b,
            "Foreign Parent",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {
                "name": "Unauthorized Child",
                "parent": str(foreign_parent.id),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            ProjectFolder.objects.filter(
                name="Unauthorized Child"
            ).exists()
        )

    def test_duplicate_root_folder_name_is_rejected(self):
        self.create_folder(
            self.project_a,
            self.user_a,
            "01_Design",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {"name": "01_Design"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_folder_names_are_case_insensitive(self):
        self.create_folder(
            self.project_a,
            self.user_a,
            "01_Design",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {"name": "01_design"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_duplicate_nested_folder_name_is_rejected(self):
        parent = self.create_folder(
            self.project_a,
            self.user_a,
            "01_Design",
        )

        self.create_folder(
            self.project_a,
            self.user_a,
            "Final Models",
            parent=parent,
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {
                "name": "Final Models",
                "parent": str(parent.id),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_same_folder_name_is_allowed_under_different_parents(self):
        parent_a = self.create_folder(
            self.project_a,
            self.user_a,
            "01_Design",
        )

        parent_b = self.create_folder(
            self.project_a,
            self.user_a,
            "02_Archive",
        )

        self.client.force_authenticate(user=self.user_a)

        response_a = self.client.post(
            self.url_a,
            {
                "name": "Models",
                "parent": str(parent_a.id),
            },
            format="json",
        )

        response_b = self.client.post(
            self.url_a,
            {
                "name": "Models",
                "parent": str(parent_b.id),
            },
            format="json",
        )

        self.assertEqual(response_a.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response_b.status_code, status.HTTP_201_CREATED)

        self.assertEqual(
            ProjectFolder.objects.filter(
                project=self.project_a,
                name="Models",
            ).count(),
            2,
        )

    def test_empty_folder_name_is_rejected(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {"name": "   "},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )


    def test_authenticated_user_can_rename_folder(self):
        folder = self.create_folder(
            self.project_a, self.user_a, "Old Name"
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            self.folder_detail_url(folder),
            {"name": "New Name"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        folder.refresh_from_db()
        self.assertEqual(folder.name, "New Name")


    def test_authenticated_user_can_move_folder_to_another_parent(self):
        source = self.create_folder(
            self.project_a, self.user_a, "Source"
        )
        destination = self.create_folder(
            self.project_a, self.user_a, "Destination"
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            self.folder_detail_url(source),
            {"parent": str(destination.id)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        source.refresh_from_db()
        self.assertEqual(source.parent, destination)


    def test_authenticated_user_can_move_folder_to_project_root(self):
        parent = self.create_folder(
            self.project_a, self.user_a, "Parent"
        )
        folder = self.create_folder(
            self.project_a, self.user_a, "Child", parent=parent
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            self.folder_detail_url(folder),
            {"parent": None},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        folder.refresh_from_db()
        self.assertIsNone(folder.parent)


    def test_duplicate_name_is_rejected_when_moving_folder(self):
        destination = self.create_folder(
            self.project_a, self.user_a, "Destination"
        )
        self.create_folder(
            self.project_a, self.user_a, "Models", parent=destination
        )
        source = self.create_folder(
            self.project_a, self.user_a, "Models"
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            self.folder_detail_url(source),
            {"parent": str(destination.id)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        source.refresh_from_db()
        self.assertIsNone(source.parent)


    def test_folder_cannot_be_moved_into_itself(self):
        folder = self.create_folder(
            self.project_a, self.user_a, "Folder"
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            self.folder_detail_url(folder),
            {"parent": str(folder.id)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


    def test_folder_cannot_be_moved_into_its_descendant(self):
        parent = self.create_folder(
            self.project_a, self.user_a, "Parent"
        )
        child = self.create_folder(
            self.project_a, self.user_a, "Child", parent=parent
        )
        descendant = self.create_folder(
            self.project_a, self.user_a, "Descendant", parent=child
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            self.folder_detail_url(parent),
            {"parent": str(descendant.id)},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        parent.refresh_from_db()
        self.assertIsNone(parent.parent)


    def test_user_cannot_update_another_company_folder(self):
        foreign_folder = self.create_folder(
            self.project_b, self.user_b, "Private Folder"
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.patch(
            reverse(
                "project-folder-detail",
                kwargs={
                    "project_id": self.project_b.id,
                    "folder_id": foreign_folder.id,
                },
            ),
            {"name": "Unauthorized Rename"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

        foreign_folder.refresh_from_db()
        self.assertEqual(foreign_folder.name, "Private Folder")


    def test_unauthenticated_user_cannot_update_folder(self):
        folder = self.create_folder(
            self.project_a, self.user_a, "Protected Folder"
        )

        response = self.client.patch(
            self.folder_detail_url(folder),
            {"name": "Unauthorized Rename"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        folder.refresh_from_db()
        self.assertEqual(folder.name, "Protected Folder")


    def test_authenticated_user_can_delete_empty_folder(self):
        folder = self.create_folder(
            project=self.project_a,
            user=self.user_a,
            name="Design",
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.delete(self.folder_detail_url(folder))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            ProjectFolder.objects.filter(pk=folder.pk).exists()
        )

    def test_deleting_folder_also_deletes_nested_folders(self):
        parent = self.create_folder(
            project=self.project_a,
            user=self.user_a,
            name="Design",
        )
        child = self.create_folder(
            project=self.project_a,
            user=self.user_a,
            name="CAD",
            parent=parent,
        )
        grandchild = self.create_folder(
            project=self.project_a,
            user=self.user_a,
            name="Versions",
            parent=child,
        )

        self.client.force_authenticate(user=self.user_a)

        response = self.client.delete(self.folder_detail_url(parent))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            ProjectFolder.objects.filter(
                pk__in=[parent.pk, child.pk, grandchild.pk]
            ).exists()
        )

    def test_deleting_folder_preserves_files_and_moves_them_to_root(self):
        # Create a three-level folder hierarchy.
        parent = self.create_folder(
            self.project_a,
            self.user_a,
            "Design",
        )

        child = self.create_folder(
            self.project_a,
            self.user_a,
            "CAD",
            parent=parent,
        )

        grandchild = self.create_folder(
            self.project_a,
            self.user_a,
            "Versions",
            parent=child,
        )

        # Upload one file into each folder.
        parent_file = self.upload_file(parent, "design.pdf")
        child_file = self.upload_file(child, "assembly.step")
        grandchild_file = self.upload_file(grandchild, "assembly_v2.step")

        # Remember storage keys before deleting folders.
        storage_names = [
            parent_file.file.name,
            child_file.file.name,
            grandchild_file.file.name,
        ]

        self.client.force_authenticate(user=self.user_a)

        # Delete the top-level folder.
        response = self.client.delete(
            self.folder_detail_url(parent)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        # All three folders should be deleted.
        self.assertFalse(
            ProjectFolder.objects.filter(
                pk__in=[parent.pk, child.pk, grandchild.pk]
            ).exists()
        )

        # All three files must still exist in the database.
        files = ProjectFile.objects.filter(
            project=self.project_a
        )

        self.assertEqual(files.count(), 3)

        # Every surviving file must now belong to the project root.
        self.assertFalse(
            files.exclude(folder__isnull=True).exists()
        )

        # The actual objects in Silo must remain untouched.
        for storage_name in storage_names:
            self.assertTrue(default_storage.exists(storage_name))

            with default_storage.open(storage_name, "rb") as stored:
                self.assertEqual(
                    stored.read(),
                    b"Test CAD file content",
                )

    def test_deleting_folder_preserves_files_and_moves_them_to_root(self):
        folder = self.create_folder(
            project=self.project_a,
            user=self.user_a,
            name="CAD",
        )

        uploaded_file = SimpleUploadedFile(
            "assembly.step",
            b"STEP test content",
            content_type="application/octet-stream",
        )

        project_file = ProjectFile.objects.create(
            project=self.project_a,
            folder=folder,
            uploaded_by=self.user_a,
            original_name="assembly.step",
            file=uploaded_file,
            file_type="step",
            file_size=len(b"STEP test content"),
        )

        storage_name = project_file.file.name
        self.uploaded_storage_names.append(storage_name)

        self.assertTrue(default_storage.exists(storage_name))

        self.client.force_authenticate(user=self.user_a)

        response = self.client.delete(self.folder_detail_url(folder))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        project_file.refresh_from_db()

        self.assertIsNone(project_file.folder)
        self.assertTrue(default_storage.exists(storage_name))
        with default_storage.open(storage_name, "rb") as stored_file:
            self.assertEqual(stored_file.read(), b"STEP test content")

    def test_user_cannot_delete_another_company_folder(self):
        folder = self.create_folder(
            project=self.project_b,
            user=self.user_b,
            name="Private",
        )

        self.client.force_authenticate(user=self.user_a)

        url = reverse(
            "project-folder-detail",
            kwargs={
                "project_id": self.project_b.id,
                "folder_id": folder.id,
            },
        )

        response = self.client.delete(url)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(
            ProjectFolder.objects.filter(pk=folder.pk).exists()
        )

    def test_unauthenticated_user_cannot_delete_folder(self):
        folder = self.create_folder(
            project=self.project_a,
            user=self.user_a,
            name="Restricted",
        )

        response = self.client.delete(self.folder_detail_url(folder))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertTrue(
            ProjectFolder.objects.filter(pk=folder.pk).exists()
        )


class ProjectFolderTemplateAPITests(APITestCase):

    def setUp(self):
        # Company A owner
        self.owner = User.objects.create_user(
            email="template_owner@example.com",
            name="Template Owner",
            password="TestPassword123!",
        )

        self.company_a = Company.objects.create(
            name="Template Company A",
            created_by=self.owner,
        )

        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.owner,
            role=CompanyMembership.Role.OWNER,
        )

        # Company A admin
        self.admin = User.objects.create_user(
            email="template_admin@example.com",
            name="Template Admin",
            password="TestPassword123!",
        )

        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.admin,
            role=CompanyMembership.Role.ADMIN,
        )

        # Company A ordinary member
        self.member = User.objects.create_user(
            email="template_member@example.com",
            name="Template Member",
            password="TestPassword123!",
        )

        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.member,
            role=CompanyMembership.Role.MEMBER,
        )

        # Company B owner
        self.other_owner = User.objects.create_user(
            email="template_other@example.com",
            name="Other Owner",
            password="TestPassword123!",
        )

        self.company_b = Company.objects.create(
            name="Template Company B",
            created_by=self.other_owner,
        )

        CompanyMembership.objects.create(
            company=self.company_b,
            user=self.other_owner,
            role=CompanyMembership.Role.OWNER,
        )

        self.list_url = reverse(
            "project-folder-template-list-create"
        )

        self.client.force_authenticate(user=self.owner)

    def create_template(self, company=None, name="Engineering Template"):
        return ProjectFolderTemplate.objects.create(
            company=company or self.company_a,
            name=name,
            created_by=self.owner,
        )

    def template_detail_url(self, template):
        return reverse(
            "project-folder-template-detail",
            kwargs={"template_id": template.id},
        )

    def item_list_url(self, template):
        return reverse(
            "project-folder-template-item-list-create",
            kwargs={"template_id": template.id},
        )

    def item_detail_url(self, template, item):
        return reverse(
            "project-folder-template-item-detail",
            kwargs={
                "template_id": template.id,
                "item_id": item.id,
            },
        )

    # --------------------------------------------------
    # Template creation and listing
    # --------------------------------------------------

    def test_owner_can_create_company_template(self):
        response = self.client.post(
            self.list_url,
            {
                "company": str(self.company_a.id),
                "name": "Mechanical Engineering",
                "description": "Mechanical project structure",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        template = ProjectFolderTemplate.objects.get(
            name="Mechanical Engineering"
        )

        self.assertEqual(template.company, self.company_a)
        self.assertEqual(template.created_by, self.owner)
        self.assertFalse(template.is_system_template)

    def test_admin_can_create_company_template(self):
        self.client.force_authenticate(user=self.admin)

        response = self.client.post(
            self.list_url,
            {
                "company": str(self.company_a.id),
                "name": "Admin Template",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_member_cannot_create_company_template(self):
        self.client.force_authenticate(user=self.member)

        response = self.client.post(
            self.list_url,
            {
                "company": str(self.company_a.id),
                "name": "Unauthorized Template",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.assertFalse(
            ProjectFolderTemplate.objects.filter(
                name="Unauthorized Template"
            ).exists()
        )

    def test_user_cannot_create_template_for_another_company(self):
        response = self.client.post(
            self.list_url,
            {
                "company": str(self.company_b.id),
                "name": "Foreign Template",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_member_can_list_own_company_and_system_templates(self):
        company_template = self.create_template()

        system_template = ProjectFolderTemplate.objects.create(
            company=None,
            name="System Engineering Template",
        )

        self.client.force_authenticate(user=self.member)

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = {
            item["id"] for item in response.data
        }

        self.assertIn(str(company_template.id), returned_ids)
        self.assertIn(str(system_template.id), returned_ids)

    def test_user_cannot_list_another_company_template(self):
        foreign_template = self.create_template(
            company=self.company_b,
            name="Private Template",
        )

        self.client.force_authenticate(user=self.owner)

        response = self.client.get(self.list_url)

        returned_ids = {
            item["id"] for item in response.data
        }

        self.assertNotIn(str(foreign_template.id), returned_ids)

    # --------------------------------------------------
    # Template retrieval, update and deletion
    # --------------------------------------------------

    def test_member_can_retrieve_company_template(self):
        template = self.create_template()

        self.client.force_authenticate(user=self.member)

        response = self.client.get(
            self.template_detail_url(template)
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], template.name)

    def test_owner_can_update_company_template(self):
        template = self.create_template()

        response = self.client.patch(
            self.template_detail_url(template),
            {"name": "Updated Engineering Template"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        template.refresh_from_db()

        self.assertEqual(
            template.name,
            "Updated Engineering Template",
        )

    def test_admin_can_delete_company_template(self):
        template = self.create_template()

        self.client.force_authenticate(user=self.admin)

        response = self.client.delete(
            self.template_detail_url(template)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            ProjectFolderTemplate.objects.filter(
                pk=template.pk
            ).exists()
        )

    def test_member_cannot_update_company_template(self):
        template = self.create_template()

        self.client.force_authenticate(user=self.member)

        response = self.client.patch(
            self.template_detail_url(template),
            {"name": "Unauthorized Update"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        template.refresh_from_db()

        self.assertEqual(template.name, "Engineering Template")

    def test_member_cannot_delete_company_template(self):
        template = self.create_template()

        self.client.force_authenticate(user=self.member)

        response = self.client.delete(
            self.template_detail_url(template)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertTrue(
            ProjectFolderTemplate.objects.filter(
                pk=template.pk
            ).exists()
        )

    def test_user_cannot_retrieve_another_company_template(self):
        template = self.create_template(
            company=self.company_b,
            name="Private Template",
        )

        response = self.client.get(
            self.template_detail_url(template)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_system_template_cannot_be_updated_or_deleted(self):
        template = ProjectFolderTemplate.objects.create(
            company=None,
            name="System Template",
        )

        update_response = self.client.patch(
            self.template_detail_url(template),
            {"name": "Changed System Template"},
            format="json",
        )

        delete_response = self.client.delete(
            self.template_detail_url(template)
        )

        self.assertEqual(
            update_response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertEqual(
            delete_response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertTrue(
            ProjectFolderTemplate.objects.filter(
                pk=template.pk
            ).exists()
        )

    # --------------------------------------------------
    # Template folder hierarchy
    # --------------------------------------------------

    def test_owner_can_create_root_template_folder(self):
        template = self.create_template()

        response = self.client.post(
            self.item_list_url(template),
            {
                "name": "CAD",
                "position": 1,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        item = ProjectFolderTemplateItem.objects.get(
            template=template,
            name="CAD",
        )

        self.assertIsNone(item.parent)

    def test_owner_can_create_nested_template_folder(self):
        template = self.create_template()

        parent = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="CAD",
            position=1,
        )

        response = self.client.post(
            self.item_list_url(template),
            {
                "name": "Assemblies",
                "parent": str(parent.id),
                "position": 1,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        child = ProjectFolderTemplateItem.objects.get(
            template=template,
            name="Assemblies",
        )

        self.assertEqual(child.parent, parent)

    def test_template_retrieval_returns_nested_hierarchy(self):
        template = self.create_template()

        cad = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="CAD",
            position=1,
        )

        ProjectFolderTemplateItem.objects.create(
            template=template,
            parent=cad,
            name="Assemblies",
            position=1,
        )

        ProjectFolderTemplateItem.objects.create(
            template=template,
            parent=cad,
            name="Parts",
            position=2,
        )

        response = self.client.get(
            self.template_detail_url(template)
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        cad_data = response.data["items"][0]

        self.assertEqual(cad_data["name"], "CAD")

        child_names = {
            child["name"] for child in cad_data["children"]
        }

        self.assertEqual(
            child_names,
            {"Assemblies", "Parts"},
        )

    def test_member_cannot_create_template_folder(self):
        template = self.create_template()

        self.client.force_authenticate(user=self.member)

        response = self.client.post(
            self.item_list_url(template),
            {"name": "Unauthorized Folder"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_user_cannot_use_parent_from_another_template(self):
        template_a = self.create_template(
            name="Template A",
        )

        template_b = self.create_template(
            name="Template B",
        )

        foreign_parent = ProjectFolderTemplateItem.objects.create(
            template=template_b,
            name="Foreign Parent",
        )

        response = self.client.post(
            self.item_list_url(template_a),
            {
                "name": "Unauthorized Child",
                "parent": str(foreign_parent.id),
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertFalse(
            ProjectFolderTemplateItem.objects.filter(
                template=template_a,
                name="Unauthorized Child",
            ).exists()
        )

    def test_owner_can_move_template_folder(self):
        template = self.create_template()

        source = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="Source",
        )

        destination = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="Destination",
        )

        response = self.client.patch(
            self.item_detail_url(template, source),
            {"parent": str(destination.id)},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )

        source.refresh_from_db()

        self.assertEqual(source.parent, destination)

    def test_template_folder_cannot_be_moved_into_descendant(self):
        template = self.create_template()

        parent = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="Parent",
        )

        child = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="Child",
            parent=parent,
        )

        response = self.client.patch(
            self.item_detail_url(template, parent),
            {"parent": str(child.id)},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        parent.refresh_from_db()

        self.assertIsNone(parent.parent)

    def test_deleting_template_folder_deletes_nested_items(self):
        template = self.create_template()

        parent = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="CAD",
        )

        child = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="Assemblies",
            parent=parent,
        )

        response = self.client.delete(
            self.item_detail_url(template, parent)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        self.assertFalse(
            ProjectFolderTemplateItem.objects.filter(
                pk__in=[parent.pk, child.pk]
            ).exists()
        )

    def test_unauthenticated_user_cannot_list_templates(self):
        self.client.force_authenticate(user=None)

        response = self.client.get(self.list_url)

        self.assertEqual(
            response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    # --------------------------------------------------
    # Audit event tests
    # --------------------------------------------------

    def test_creating_template_records_audit_event(self):
        response = self.client.post(
            self.list_url,
            {
                "company": str(self.company_a.id),
                "name": "Audited Template",
                "description": "Template audit test",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        event = AuditEvent.objects.get(
            event_type="project.folder_template.created",
            company=self.company_a,
        )

        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.metadata["template_name"], "Audited Template")


    def test_updating_template_records_audit_event(self):
        template = self.create_template(name="Original Template")

        response = self.client.patch(
            self.template_detail_url(template),
            {"name": "Updated Template"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        event = AuditEvent.objects.get(
            event_type="project.folder_template.updated",
            company=self.company_a,
        )

        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.metadata["old_name"], "Original Template")
        self.assertEqual(event.metadata["new_name"], "Updated Template")


    def test_deleting_template_records_audit_event(self):
        template = self.create_template(name="Template To Delete")

        response = self.client.delete(
            self.template_detail_url(template)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        event = AuditEvent.objects.get(
            event_type="project.folder_template.deleted",
            company=self.company_a,
        )

        self.assertEqual(event.actor, self.owner)
        self.assertEqual(
            event.metadata["template_name"],
            "Template To Delete",
        )


    def test_creating_template_item_records_audit_event(self):
        template = self.create_template()

        response = self.client.post(
            self.item_list_url(template),
            {
                "name": "CAD",
                "position": 1,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        event = AuditEvent.objects.get(
            event_type="project.folder_template.item.created",
            company=self.company_a,
        )

        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.metadata["item_name"], "CAD")
        self.assertEqual(
            event.metadata["template_id"],
            str(template.id),
        )


    def test_updating_template_item_records_audit_event(self):
        template = self.create_template()

        item = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="CAD",
        )

        response = self.client.patch(
            self.item_detail_url(template, item),
            {"name": "CAD Models"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        event = AuditEvent.objects.get(
            event_type="project.folder_template.item.updated",
            company=self.company_a,
        )

        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.metadata["old_name"], "CAD")
        self.assertEqual(event.metadata["new_name"], "CAD Models")


    def test_deleting_template_item_records_audit_event(self):
        template = self.create_template()

        item = ProjectFolderTemplateItem.objects.create(
            template=template,
            name="CAD",
        )

        response = self.client.delete(
            self.item_detail_url(template, item)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )

        event = AuditEvent.objects.get(
            event_type="project.folder_template.item.deleted",
            company=self.company_a,
        )

        self.assertEqual(event.actor, self.owner)
        self.assertEqual(event.metadata["item_name"], "CAD")


    def test_unauthorized_template_operation_does_not_record_audit_event(self):
        template = self.create_template()

        self.client.force_authenticate(user=self.member)

        initial_count = AuditEvent.objects.count()

        response = self.client.patch(
            self.template_detail_url(template),
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertEqual(
            AuditEvent.objects.count(),
            initial_count,
        )


    def test_archived_company_template_is_hidden_from_list(self):
        template = self.create_template()

        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)

        returned_ids = {
            item["id"] for item in response.data
        }

        self.assertNotIn(str(template.id), returned_ids)

    def test_archived_company_template_cannot_be_retrieved(self):
        template = self.create_template()

        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        response = self.client.get(
            self.template_detail_url(template)
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_archived_company_owner_cannot_create_template(self):
        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        response = self.client.post(
            self.list_url,
            {
                "company": str(self.company_a.id),
                "name": "Archived Company Template",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self.assertFalse(
            ProjectFolderTemplate.objects.filter(
                name="Archived Company Template"
            ).exists()
        )

    def test_archived_company_owner_cannot_update_or_delete_template(self):
        template = self.create_template()

        self.company_a.is_archived = True
        self.company_a.save(update_fields=["is_archived"])

        update_response = self.client.patch(
            self.template_detail_url(template),
            {"name": "Updated Archived Template"},
            format="json",
        )

        delete_response = self.client.delete(
            self.template_detail_url(template)
        )

        self.assertEqual(
            update_response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.assertEqual(
            delete_response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

        template.refresh_from_db()

        self.assertEqual(template.name, "Engineering Template")

