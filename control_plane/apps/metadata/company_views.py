
from django.shortcuts import get_object_or_404

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import PermissionDenied

from ..companies.models import Company, CompanyMembership
from .models import MetadataField
from .serializers import (
    MetadataFieldManagementSerializer,
)

from .models import MetadataTemplate
from .serializers import CompanyMetadataTemplateSerializer


class CompanyMetadataTemplateListCreateView(generics.ListCreateAPIView):

    serializer_class = CompanyMetadataTemplateSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        company = self.get_company()

        membership = CompanyMembership.objects.filter(
            company=company,
            user=request.user,
        ).first()

        if not membership or membership.role not in {
            CompanyMembership.Role.OWNER,
            CompanyMembership.Role.ADMIN,
        }:
            raise PermissionDenied(
                "Only company owners and administrators can create templates."
            )

        return super().create(request, *args, **kwargs)

    def get_company(self):
        return get_object_or_404(
            Company.objects.filter(
                memberships__user=self.request.user,
                is_archived=False,
            ).distinct(),
            pk=self.kwargs["company_id"],
        )

    def get_queryset(self):
        company = self.get_company()

        return MetadataTemplate.objects.filter(
            company=company,
            target_type=MetadataTemplate.TargetType.FILE,
        ).order_by("name")

    def perform_create(self, serializer):
        company = self.get_company()

        membership = CompanyMembership.objects.filter(
            company=company,
            user=self.request.user,
        ).first()

        if not membership or membership.role not in {
            CompanyMembership.Role.OWNER,
            CompanyMembership.Role.ADMIN,
        }:
            raise PermissionDenied(
                "Only company owners and administrators can create templates."
            )

        serializer.save(company=company)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["company"] = self.get_company()
        return context

class CompanyMetadataTemplateDetailView(generics.RetrieveUpdateDestroyAPIView):

    serializer_class = CompanyMetadataTemplateSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "pk"
    lookup_url_kwarg = "template_id"

    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_company(self):
        return get_object_or_404(
            Company.objects.filter(
                memberships__user=self.request.user,
                is_archived=False,
            ).distinct(),
            pk=self.kwargs["company_id"],
        )

    def get_queryset(self):
        company = self.get_company()

        return MetadataTemplate.objects.filter(
            company=company,
            target_type=MetadataTemplate.TargetType.FILE,
        )

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)

        if request.method in {"PATCH", "PUT", "DELETE"}:
            membership = CompanyMembership.objects.filter(
                company=obj.company,
                user=request.user,
                role__in=[
                    CompanyMembership.Role.OWNER,
                    CompanyMembership.Role.ADMIN,
                ],
            ).exists()

            if not membership:
                raise PermissionDenied(
                    "Only company owners and administrators can modify templates."
                )

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["company"] = self.get_company()
        return context


class CompanyMetadataFieldListCreateView(generics.ListCreateAPIView):
    serializer_class = MetadataFieldManagementSerializer
    permission_classes = [IsAuthenticated]

    def get_template(self):
        company = get_object_or_404(
            Company.objects.filter(
                memberships__user=self.request.user,
                is_archived=False,
            ).distinct(),
            pk=self.kwargs["company_id"],
        )

        return get_object_or_404(
            MetadataTemplate,
            pk=self.kwargs["template_id"],
            company=company,
            target_type=MetadataTemplate.TargetType.FILE,
        )

    def get_queryset(self):
        template = self.get_template()

        return template.fields.all().order_by("position", "label")

    def perform_create(self, serializer):
        template = self.get_template()

        membership = CompanyMembership.objects.filter(
            company=template.company,
            user=self.request.user,
        ).first()

        if not membership or membership.role not in {
            CompanyMembership.Role.OWNER,
            CompanyMembership.Role.ADMIN,
        }:
            raise PermissionDenied(
                "Only company owners and administrators can create fields."
            )

        serializer.save(template=template)


class CompanyMetadataFieldDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = MetadataFieldManagementSerializer
    permission_classes = [IsAuthenticated]

    lookup_field = "pk"
    lookup_url_kwarg = "field_id"

    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_template(self):
        company = get_object_or_404(
            Company.objects.filter(
                memberships__user=self.request.user,
                is_archived=False,
            ).distinct(),
            pk=self.kwargs["company_id"],
        )

        return get_object_or_404(
            MetadataTemplate,
            pk=self.kwargs["template_id"],
            company=company,
            target_type=MetadataTemplate.TargetType.FILE,
        )

    def get_queryset(self):
        template = self.get_template()

        return MetadataField.objects.filter(
            template=template
        )

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)

        if request.method in {"PATCH", "PUT", "DELETE"}:
            membership = CompanyMembership.objects.filter(
                company=obj.template.company,
                user=request.user,
                role__in=[
                    CompanyMembership.Role.OWNER,
                    CompanyMembership.Role.ADMIN,
                ],
            ).exists()

            if not membership:
                raise PermissionDenied(
                    "Only company owners and administrators can modify fields."
                )

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active"])