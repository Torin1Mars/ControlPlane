from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated

from ..models import ProjectFolderTemplate, ProjectFolderTemplateItem
from ..serializers import (
    ProjectFolderTemplateItemSerializer,
    ProjectFolderTemplateSerializer,
)
from ...audit.services import get_client_ip, record_audit_event
from ...companies.models import Company
from ..services.folder_templates import (
    get_accessible_templates,
    require_template_management_permission,
)


class ProjectFolderTemplateListCreateView(generics.ListCreateAPIView):
    serializer_class = ProjectFolderTemplateSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_accessible_templates(
            self.request.user
        ).select_related(
            "company",
            "created_by",
        )

    @transaction.atomic
    def perform_create(self, serializer):
        company_id = self.request.data.get("company")

        if not company_id:
            raise ValidationError({
                "company": "Company ID is required."
            })

        require_template_management_permission(
            self.request.user,
            company_id,
            "Only company owners and admins can create templates.",
        )

        company = get_object_or_404(
            Company,
            pk=company_id,
        )

        template = serializer.save(
            company=company,
            created_by=self.request.user,
        )

        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="project.folder_template.created",
            description=(
                f"Folder template '{template.name}' was created."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "description": template.description,
            },
            ip_address=get_client_ip(self.request),
        )


class ProjectFolderTemplateDetailView(
    generics.RetrieveUpdateDestroyAPIView
):

    serializer_class = ProjectFolderTemplateSerializer
    permission_classes = [IsAuthenticated]

    lookup_url_kwarg = "template_id"

    def get_queryset(self):
        return get_accessible_templates(
            self.request.user
        ).select_related(
            "company",
            "created_by",
        )

    def check_template_management_permission(self):
        template = self.get_object()

        require_template_management_permission(
            self.request.user,
            template.company_id,
            "Only company owners and admins can manage this template.",
        )

        return template

    @transaction.atomic
    def perform_update(self, serializer):
        template = self.check_template_management_permission()

        old_name = template.name
        old_description = template.description

        template = serializer.save()

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.updated",
            description=(
                f"Folder template '{template.name}' was updated."
            ),
            metadata={
                "template_id": str(template.id),
                "old_name": old_name,
                "new_name": template.name,
                "old_description": old_description,
                "new_description": template.description,
            },
            ip_address=get_client_ip(self.request),
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        require_template_management_permission(
            self.request.user,
            instance.company_id,
            "Only company owners and admins can delete this template.",
        )

        template_id = str(instance.id)
        template_name = instance.name
        company = instance.company

        record_audit_event(
            actor=self.request.user,
            company=company,
            event_type="project.folder_template.deleted",
            description=(
                f"Folder template '{template_name}' was deleted."
            ),
            metadata={
                "template_id": template_id,
                "template_name": template_name,
            },
            ip_address=get_client_ip(self.request),
        )

        instance.delete()


class ProjectFolderTemplateItemListCreateView(
    generics.ListCreateAPIView
):

    serializer_class = ProjectFolderTemplateItemSerializer
    permission_classes = [IsAuthenticated]

    def get_template(self):
        return get_object_or_404(
            get_accessible_templates(self.request.user),
            pk=self.kwargs["template_id"],
        )

    def get_queryset(self):
        template = self.get_template()

        return template.items.filter(
            parent__isnull=True
        ).prefetch_related("children")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["template"] = self.get_template()
        return context

    @transaction.atomic
    def perform_create(self, serializer):
        template = self.get_template()

        require_template_management_permission(
            self.request.user,
            template.company_id,
            "Only company owners and admins can manage template folders.",
        )

        item = serializer.save(template=template)

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.item.created",
            description=(
                f"Folder '{item.name}' was created "
                f"in template '{template.name}'."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "item_id": str(item.id),
                "item_name": item.name,
                "parent_id": (
                    str(item.parent_id) if item.parent_id else None
                ),
                "position": item.position,
            },
            ip_address=get_client_ip(self.request),
        )


class ProjectFolderTemplateItemDetailView(
    generics.RetrieveUpdateDestroyAPIView
):

    serializer_class = ProjectFolderTemplateItemSerializer
    permission_classes = [IsAuthenticated]

    lookup_url_kwarg = "item_id"

    def get_template(self):
        return get_object_or_404(
            get_accessible_templates(self.request.user),
            pk=self.kwargs["template_id"],
        )

    def get_queryset(self):
        return self.get_template().items.select_related(
            "template",
            "parent",
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["template"] = self.get_template()
        return context

    def check_management_permission(self):
        template = self.get_template()

        require_template_management_permission(
            self.request.user,
            template.company_id,
            "Only company owners and admins can manage template folders.",
        )

        return template

    @transaction.atomic
    def perform_update(self, serializer):
        template = self.check_management_permission()

        item = serializer.instance

        old_name = item.name
        old_parent_id = (
            str(item.parent_id) if item.parent_id else None
        )
        old_position = item.position

        item = serializer.save()

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.item.updated",
            description=(
                f"Folder '{item.name}' was updated "
                f"in template '{template.name}'."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "item_id": str(item.id),
                "old_name": old_name,
                "new_name": item.name,
                "old_parent_id": old_parent_id,
                "new_parent_id": (
                    str(item.parent_id) if item.parent_id else None
                ),
                "old_position": old_position,
                "new_position": item.position,
            },
            ip_address=get_client_ip(self.request),
        )

    @transaction.atomic
    def perform_destroy(self, instance):
        template = self.check_management_permission()

        item_id = str(instance.id)
        item_name = instance.name
        parent_id = (
            str(instance.parent_id) if instance.parent_id else None
        )

        record_audit_event(
            actor=self.request.user,
            company=template.company,
            event_type="project.folder_template.item.deleted",
            description=(
                f"Folder '{item_name}' was deleted "
                f"from template '{template.name}'."
            ),
            metadata={
                "template_id": str(template.id),
                "template_name": template.name,
                "item_id": item_id,
                "item_name": item_name,
                "parent_id": parent_id,
            },
            ip_address=get_client_ip(self.request),
        )

        instance.delete()
