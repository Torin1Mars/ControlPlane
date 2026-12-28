from django.urls import path

from .views import CompanyListCreateView

from ..metadata.company_views import (
    CompanyMetadataTemplateListCreateView,
    CompanyMetadataTemplateDetailView,
    CompanyMetadataFieldListCreateView,
    CompanyMetadataFieldDetailView,
)

urlpatterns = [
    path("", CompanyListCreateView.as_view(), name="company-list-create"),
    path("<int:company_id>/metadata/templates/",CompanyMetadataTemplateListCreateView.as_view(),
        name="company-metadata-template-list-create"),
    path("<int:company_id>/metadata/templates/<uuid:template_id>/", CompanyMetadataTemplateDetailView.as_view(),
        name="company-metadata-template-detail"),
    path("<int:company_id>/metadata/templates/<uuid:template_id>/fields/", CompanyMetadataFieldListCreateView.as_view(),
        name="company-metadata-field-list-create"),
    path("<int:company_id>/metadata/templates/<uuid:template_id>/fields/<uuid:field_id>/", CompanyMetadataFieldDetailView.as_view(),
        name="company-metadata-field-detail",
    ),
]