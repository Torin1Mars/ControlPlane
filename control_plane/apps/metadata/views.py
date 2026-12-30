
from django.shortcuts import get_object_or_404
from django.db import models

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import MetadataTemplate, MetadataRecord
from .serializers import (
    MetadataTemplateSerializer,
    MetadataRecordSerializer,
)


class MetadataTemplateListView(generics.ListAPIView):
    """
    List active FILE metadata templates available to the user.

    Includes:
    - System templates.
    - Templates belonging to active companies where the user is a member.
    """

    serializer_class = MetadataTemplateSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        return (
            MetadataTemplate.objects
            .filter(
                target_type=MetadataTemplate.TargetType.FILE,
                is_active=True,
            )
            .filter(
                models.Q(company__isnull=True)
                | models.Q(
                    company__memberships__user=user,
                    company__is_archived=False,
                )
            )
            .prefetch_related("fields")
            .distinct()
            .order_by("company_id", "name")
        )


class MetadataTemplateDetailView(generics.RetrieveAPIView):
    """
    Retrieve an available metadata template and its active fields.
    """

    serializer_class = MetadataTemplateSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "pk"
    lookup_url_kwarg = "template_id"

    def get_queryset(self):
        user = self.request.user

        return (
            MetadataTemplate.objects
            .filter(
                target_type=MetadataTemplate.TargetType.FILE,
                is_active=True,
            )
            .filter(
                models.Q(company__isnull=True)
                | models.Q(
                    company__memberships__user=user,
                    company__is_archived=False,
                )
            )
            .prefetch_related("fields")
            .distinct()
        )


class MetadataRecordDetailView(generics.RetrieveUpdateAPIView):
    """
    Retrieve or update metadata belonging to an accessible ProjectFile.

    Metadata records belonging to archived companies are inaccessible.
    """

    serializer_class = MetadataRecordSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "pk"
    lookup_url_kwarg = "record_id"

    def get_queryset(self):
        user = self.request.user

        return (
            MetadataRecord.objects
            .filter(
                project_file__project__workspace__company__memberships__user=user,
                project_file__project__workspace__company__is_archived=False,
            )
            .select_related(
                "template",
                "created_by",
                "updated_by",
                "project_file",
            )
        )

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)
