from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import default_storage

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

    def test_authenticated_user_can_upload_file(self):
        self.client.force_authenticate(user=self.user_a)

        response = self.client.post(
            self.url_a,
            {"file": self.make_file()},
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
        self.assertTrue(default_storage.exists(file_record.file.name))

    def test_authenticated_user_can_list_own_project_files(self):
        self.client.force_authenticate(user=self.user_a)

        upload_response = self.client.post(
            self.url_a,
            {"file": self.make_file()},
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
            {"file": self.make_file()},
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
            {"file": self.make_file()},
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
                {"file": self.make_file("assembly.step")},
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
            {"file": self.make_file("assembly.step")},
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
            {"file": self.make_file("private.step")},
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
            {"file": self.make_file()},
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
            {"file": self.make_file("assembly.step")},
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
            {"file": self.make_file("private.step")},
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
            {"file": self.make_file("assembly.step")},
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



    def test_authenticated_user_can_upload_file_into_folder(self):
        folder = self.create_folder(self.project_a, self.user_a, "CAD")
        self.client.force_authenticate(user=self.user_a)
        response = self.client.post(
            self.url_a,
            {"file": self.make_file(), "folder": str(folder.id)},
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
            {"file": self.make_file(), "folder": str(foreign_folder.id)},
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
            {"file": self.make_file(), "folder": str(source.id)},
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
            {"file": self.make_file(), "folder": str(folder.id)},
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
            self.url_a, {"file": self.make_file()}, format="multipart"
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
            self.url_b, {"file": self.make_file("private.step")}, format="multipart"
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
            self.url_a, {"file": self.make_file()}, format="multipart"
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
