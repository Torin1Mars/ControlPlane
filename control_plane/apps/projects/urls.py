
from django.urls import path

from .views import (
    ProjectListCreateView,
    ProjectDetailView,
    ProjectFileListCreateView,
    ProjectFileDownloadView,
    ProjectFileDeleteView,
    ProjectFolderListCreateView,
)

urlpatterns = [
    path("", ProjectListCreateView.as_view(),name="project-list-create"),
    path("<uuid:pk>/", ProjectDetailView.as_view(),name="project-detail"),
    path("<uuid:project_id>/files/", ProjectFileListCreateView.as_view(),name="project-file-list-create"),
    path("<uuid:project_id>/files/<uuid:file_id>/download/",ProjectFileDownloadView.as_view(), name="project-file-download"),
    path("<uuid:project_id>/files/<uuid:file_id>/",ProjectFileDeleteView.as_view(), name="project-file-delete"),
    path("<uuid:project_id>/folders/", ProjectFolderListCreateView.as_view(), name="project-folder-list-create"),
]
