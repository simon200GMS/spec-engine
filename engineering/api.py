"""DRF API for the engineering workspace.

Session-authenticated JSON API exposing the core resources. Project-scoped
resources are filtered to what the requesting user may see (via
services.visible_projects), so the API honours the same access rules as the UI.
"""

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import IsEngineer

from . import ai, services
from .models import (
    BomLine,
    Component,
    DesignDecision,
    Discussion,
    EngineeringTask,
    ProjectAssignment,
    ProjectComponent,
    ProjectFile,
    SectionComment,
    SpecReview,
    Supplier,
)
from .serializers import (
    AssignmentSerializer,
    BomLineSerializer,
    ComponentSerializer,
    DesignDecisionSerializer,
    DiscussionSerializer,
    EngineeringTaskSerializer,
    ProjectComponentSerializer,
    ProjectFileSerializer,
    ProjectSerializer,
    SectionCommentSerializer,
    SpecReviewSerializer,
    SupplierSerializer,
)


class ProjectViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ProjectSerializer
    filterset_fields = ["status"]
    search_fields = ["title", "idea"]

    def get_queryset(self):
        return services.visible_projects(self.request.user)

    @action(detail=True, methods=["post"])
    def assist(self, request, pk=None):
        """Ask the AI engineering assistant about this project."""
        project = self.get_object()
        question = (request.data.get("question") or "").strip()
        if not question:
            return Response({"detail": "question is required"}, status=400)
        msg = ai.ask(project, question, request.user)
        return Response({"answer": msg.content})


class _ProjectScopedViewSet(viewsets.ModelViewSet):
    """Base for resources that hang off a project the user can see."""

    permission_classes = [IsEngineer]
    project_field = "project"

    def get_queryset(self):
        projects = services.visible_projects(self.request.user)
        return self.model.objects.filter(**{f"{self.project_field}__in": projects})


class ComponentViewSet(viewsets.ModelViewSet):
    """Global catalog (not project-scoped)."""

    queryset = Component.objects.all()
    serializer_class = ComponentSerializer
    permission_classes = [IsEngineer]
    filterset_fields = ["category", "is_active", "manufacturer"]
    search_fields = ["name", "manufacturer", "part_number"]
    ordering_fields = ["unit_cost", "name", "power_draw_ma"]


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [IsEngineer]
    search_fields = ["name", "country"]


class TaskViewSet(_ProjectScopedViewSet):
    model = EngineeringTask
    serializer_class = EngineeringTaskSerializer
    filterset_fields = ["project", "status", "kind", "priority", "assignee"]
    search_fields = ["title", "notes"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class BomLineViewSet(_ProjectScopedViewSet):
    model = BomLine
    serializer_class = BomLineSerializer
    filterset_fields = ["project", "category", "supplier"]
    search_fields = ["name", "reference"]


class ProjectComponentViewSet(_ProjectScopedViewSet):
    model = ProjectComponent
    serializer_class = ProjectComponentSerializer
    filterset_fields = ["project", "category"]


class DesignDecisionViewSet(_ProjectScopedViewSet):
    model = DesignDecision
    serializer_class = DesignDecisionSerializer
    filterset_fields = ["project", "category"]

    def perform_create(self, serializer):
        serializer.save(engineer=self.request.user)


class DiscussionViewSet(_ProjectScopedViewSet):
    model = Discussion
    serializer_class = DiscussionSerializer
    filterset_fields = ["project", "source"]

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)


class ProjectFileViewSet(_ProjectScopedViewSet):
    model = ProjectFile
    serializer_class = ProjectFileSerializer
    filterset_fields = ["project", "kind"]

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)


class SpecReviewViewSet(_ProjectScopedViewSet):
    model = SpecReview
    serializer_class = SpecReviewSerializer
    filterset_fields = ["project", "status"]

    def perform_create(self, serializer):
        serializer.save(reviewer=self.request.user)


class SectionCommentViewSet(_ProjectScopedViewSet):
    model = SectionComment
    serializer_class = SectionCommentSerializer
    filterset_fields = ["project", "section_key"]

    def perform_create(self, serializer):
        serializer.save(author=self.request.user)


class AssignmentViewSet(_ProjectScopedViewSet):
    model = ProjectAssignment
    serializer_class = AssignmentSerializer
    permission_classes = [IsEngineer]
    filterset_fields = ["project", "engineer", "role"]

    def perform_create(self, serializer):
        serializer.save(assigned_by=self.request.user)
