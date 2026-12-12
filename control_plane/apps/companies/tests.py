import os

from rest_framework import status
from rest_framework.test import APITestCase

from .models import Company, CompanyMembership
from ..accounts.models import User
from ..workspaces.models import Workspace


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