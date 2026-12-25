from django.urls import path

from .views import (
    MetadataTemplateListView,
    MetadataTemplateDetailView,
    MetadataRecordDetailView,
)

urlpatterns = [
    path("templates/", MetadataTemplateListView.as_view(), name="metadata-template-list"),
    path("templates/<uuid:template_id>/", MetadataTemplateDetailView.as_view(), name="metadata-template-detail"),
    path("records/<uuid:record_id>/", MetadataRecordDetailView.as_view(), name="metadata-record-detail"),
]