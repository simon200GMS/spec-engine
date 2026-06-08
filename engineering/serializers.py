from rest_framework import serializers

from specs.models import Product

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


class ProjectSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    review_status = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = ["id", "title", "idea", "status", "review_status", "created_at"]

    def get_review_status(self, obj):
        review = getattr(obj, "spec_review", None)
        return review.status if review else "pending"


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"


class ComponentSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Component
        fields = [
            "id", "category", "category_display", "name", "manufacturer",
            "part_number", "description", "unit_cost", "power_draw_ma",
            "capacity_mah", "voltage", "attributes", "datasheet_url", "is_active",
        ]


class ProjectComponentSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    unit_cost = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = ProjectComponent
        fields = [
            "id", "project", "category", "component", "name_override",
            "quantity", "unit_cost_override", "unit_cost", "line_total",
            "supplier", "display_name", "updated_at",
        ]


class BomLineSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = BomLine
        fields = [
            "id", "project", "order", "reference", "component", "name",
            "category", "description", "quantity", "unit_cost", "supplier",
            "notes", "line_total",
        ]


class EngineeringTaskSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)

    class Meta:
        model = EngineeringTask
        fields = [
            "id", "project", "kind", "kind_display", "title", "status",
            "status_display", "priority", "assignee", "due_date", "notes",
            "is_overdue", "created_at", "updated_at",
        ]


class DesignDecisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = DesignDecision
        fields = [
            "id", "project", "category", "title", "original_value",
            "new_value", "reason", "engineer", "created_at",
        ]
        read_only_fields = ["engineer", "created_at"]


class DiscussionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Discussion
        fields = ["id", "project", "author", "source", "body", "internal_only", "created_at"]
        read_only_fields = ["author", "created_at"]


class ProjectFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectFile
        fields = [
            "id", "project", "kind", "file", "title", "description",
            "uploaded_by", "uploaded_at",
        ]
        read_only_fields = ["uploaded_by", "uploaded_at"]


class SpecReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = SpecReview
        fields = ["id", "project", "status", "reviewer", "summary", "decided_at", "updated_at"]
        read_only_fields = ["reviewer", "decided_at", "updated_at"]


class SectionCommentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SectionComment
        fields = ["id", "project", "section_key", "author", "body", "created_at"]
        read_only_fields = ["author", "created_at"]


class AssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectAssignment
        fields = ["id", "project", "engineer", "role", "assigned_at"]
        read_only_fields = ["assigned_at"]
