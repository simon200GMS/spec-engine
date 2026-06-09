from django.urls import path

from . import views

app_name = "lifecycle"

urlpatterns = [
    path("p/<int:pk>/compliance/", views.compliance, name="compliance"),
    path("p/<int:pk>/compliance/add/", views.compliance_add, name="compliance_add"),
    path("p/<int:pk>/compliance/<int:item_id>/status/", views.compliance_status, name="compliance_status"),

    path("p/<int:pk>/prototyping/", views.prototyping, name="prototyping"),
    path("p/<int:pk>/prototyping/build/", views.build_add, name="build_add"),
    path("p/<int:pk>/prototyping/<int:build_id>/status/", views.build_status, name="build_status"),
    path("p/<int:pk>/prototyping/<int:build_id>/test/", views.test_add, name="test_add"),

    path("p/<int:pk>/production/", views.production, name="production"),
    path("p/<int:pk>/production/add/", views.production_add, name="production_add"),
    path("p/<int:pk>/production/<int:order_id>/status/", views.production_status, name="production_status"),

    path("p/<int:pk>/launch/", views.launch, name="launch"),
    path("p/<int:pk>/launch/add/", views.launch_add, name="launch_add"),
    path("p/<int:pk>/launch/<int:item_id>/toggle/", views.launch_toggle, name="launch_toggle"),

    path("p/<int:pk>/agents/", views.agents_console, name="agents_console"),
    path("p/<int:pk>/agents/run/", views.agent_run, name="agent_run"),
]
