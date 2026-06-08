"""URL configuration for the AI Product Development Platform."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("specs.urls")),
]
