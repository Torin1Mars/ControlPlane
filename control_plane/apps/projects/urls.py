
from django.urls import path

from .views import (
    ProjectListCreateView,
    ProjectDetailView,
    ProjectFileListCreateView,
    ProjectFileDownloadView,
    ProjectFolderListCreateView,
    ProjectFolderDetailView,
    ProjectFileDetailView,
    ProjectFolderTemplateListCreateView,
    ProjectFolderTemplateDetailView,
    ProjectFolderTemplateItemListCreateView,
    ProjectFolderTemplateItemDetailView,
    ProjectFileBulkMoveView,
    ProjectFileBulkDeleteView,
)

urlpatterns = [
    # Project folder templates
    path("folder-templates/", ProjectFolderTemplateListCreateView.as_view(),name="project-folder-template-list-create"),
    path("folder-templates/<uuid:template_id>/", ProjectFolderTemplateDetailView.as_view(), name="project-folder-template-detail"),
    path("folder-templates/<uuid:template_id>/items/", ProjectFolderTemplateItemListCreateView.as_view(), name="project-folder-template-item-list-create"),
    path("folder-templates/<uuid:template_id>/items/<uuid:item_id>/", ProjectFolderTemplateItemDetailView.as_view(), name="project-folder-template-item-detail"),

    # Projects
    path("", ProjectListCreateView.as_view(), name="project-list-create"),
    path("<uuid:pk>/", ProjectDetailView.as_view(), name="project-detail"),

    # Project files
    path("<uuid:project_id>/files/", ProjectFileListCreateView.as_view(), name="project-file-list-create"),
    path("<uuid:project_id>/files/bulk-move/", ProjectFileBulkMoveView.as_view(), name="project-file-bulk-move"),
    path("<uuid:project_id>/files/bulk-delete/", ProjectFileBulkDeleteView.as_view(), name="project-file-bulk-delete"),
    path("<uuid:project_id>/files/<uuid:file_id>/download/", ProjectFileDownloadView.as_view(), name="project-file-download"),
    path("<uuid:project_id>/files/<uuid:file_id>/", ProjectFileDetailView.as_view(), name="project-file-detail"),

    # Project folders
    path("<uuid:project_id>/folders/", ProjectFolderListCreateView.as_view(), name="project-folder-list-create"),
    path("<uuid:project_id>/folders/<uuid:folder_id>/", ProjectFolderDetailView.as_view(), name="project-folder-detail"),
]
