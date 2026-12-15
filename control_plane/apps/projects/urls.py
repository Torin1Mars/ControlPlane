from django.urls import path

from .views import (
    ProjectListCreateView,
    ProjectDetailView,
    ProjectFileListCreateView,
)

urlpatterns = [
    path("",ProjectListCreateView.as_view(),name="project-list-create"),
    path("<uuid:pk>/", ProjectDetailView.as_view(),name="project-detail"),
    path("<uuid:project_id>/files/",ProjectFileListCreateView.as_view(),name="project-file-list-create"),
]
