from django.shortcuts import get_object_or_404

from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from django.db import models

from .models import MetadataTemplate, MetadataRecord
from .serializers import (
    MetadataTemplateSerializer,
    MetadataRecordSerializer,
)

# Create your views here.

class MetadataTemplateListView(generics.ListAPIView):
    """
    List active FILE metadata templates available to the user.

    Includes:
    - System templates.
    - Templates belonging to companies where the user is a member.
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
                | models.Q(company__memberships__user=user)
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
                | models.Q(company__memberships__user=user)
            )
            .prefetch_related("fields")
            .distinct()
        )


class MetadataRecordDetailView(generics.RetrieveUpdateAPIView):
    """
    Retrieve or update metadata belonging to an accessible ProjectFile.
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
                project_file__project__workspace__company__memberships__user=user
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
