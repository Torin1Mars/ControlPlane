from django.test import TestCase

# Create your tests here.


from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.files.storage import default_storage

from ..accounts.models import User
from ..companies.models import Company, CompanyMembership
from ..workspaces.models import Workspace
from ..projects.models import Project, ProjectFolder, ProjectFile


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
            "project-file-delete",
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
            "project-file-delete",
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
                "project-file-delete",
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


class ProjectFolderAPITests(APITestCase):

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
