from django.test import TestCase

# Create your tests here.


from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from ..accounts.models import User
from ..companies.models import Company, CompanyMembership
from ..workspaces.models import Workspace
from ..projects.models import Project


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
