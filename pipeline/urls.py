from django.urls import path

from . import views

app_name = "pipeline"

urlpatterns = [
    path("p/<int:pk>/pipeline/", views.board, name="board"),
    path("p/<int:pk>/pipeline/start/", views.stage_start, name="stage_start"),
    path("p/<int:pk>/pipeline/stage/<int:stage_id>/gate/", views.gate_request, name="gate_request"),
    path("p/<int:pk>/pipeline/gate/<int:gate_id>/decide/", views.gate_decide, name="gate_decide"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/read/", views.mark_read, name="mark_read"),

    path("command-center/", views.command_center, name="command_center"),
    path("command-center/action/<int:action_id>/", views.action_decide, name="action_decide"),
    path("command-center/policy/<int:policy_id>/", views.policy_update, name="policy_update"),
]
