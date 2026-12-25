"""
URL configuration for control_plane project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
import os

from django.contrib import admin
from django.http import JsonResponse
from django.urls import path, include
from apps.accounts.models import User
from dotenv import load_dotenv

from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

load_dotenv()

api_ver = os.getenv("API_VERSION", "v1")

urlpatterns = [
    path('admin/', admin.site.urls),
    path('health/', lambda request: JsonResponse({"DatabaseCount": User.objects.count()})),

    path(f"api/{api_ver}/accounts/", include("apps.accounts.urls")),
    path(f"api/{api_ver}/companies/", include('apps.companies.urls')),
    path(f"api/{api_ver}/workspaces/", include('apps.workspaces.urls')),
    path(f"api/{api_ver}/modules/", include('apps.modules_registry.urls')),
    path(f"api/{api_ver}/provisioning/", include('apps.provisioning.urls')),
    path(f"api/{api_ver}/projects/", include("apps.projects.urls")),
    path(f"api/{api_ver}/audit/", include('apps.audit.urls')),
    path(f"api/{api_ver}/metadata/", include("apps.metadata.urls")),


    path("api/schema/",SpectacularAPIView.as_view(),name="schema"),
    path("api/docs/",SpectacularSwaggerView.as_view(url_name="schema"),name="swagger-ui"),
    path("api/redoc/",SpectacularRedocView.as_view(url_name="schema"),name="redoc"),
]

