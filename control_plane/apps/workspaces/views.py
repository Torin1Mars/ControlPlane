from django.shortcuts import render
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .models import Workspace
from .serializers import WorkspaceSerializer


# Create your views here.

class WorkspaceListView(generics.ListAPIView):

    serializer_class = WorkspaceSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Workspace.objects.filter(
            company__memberships__user=self.request.user,
            company__is_archived=False,
        ).select_related("company").distinct()


class WorkspaceDetailView(generics.RetrieveAPIView):

    serializer_class = WorkspaceSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Workspace.objects.filter(
            company__memberships__user=self.request.user
        ).select_related("company").distinct()