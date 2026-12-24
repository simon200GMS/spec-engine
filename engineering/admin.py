from django.contrib import admin

from .models import (
    AssistantMessage,
    AssistantThread,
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
    TaskAttachment,
)


@admin.register(Component)
class ComponentAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "manufacturer", "unit_cost", "is_active")
    list_filter = ("category", "is_active", "manufacturer")
    search_fields = ("name", "manufacturer", "part_number")


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "country", "website")
    search_fields = ("name",)


@admin.register(ProjectAssignment)
class ProjectAssignmentAdmin(admin.ModelAdmin):
    list_display = ("project", "engineer", "role", "assigned_at")
    list_filter = ("role",)


@admin.register(EngineeringTask)
class EngineeringTaskAdmin(admin.ModelAdmin):
    list_display = (
        "title", "project", "kind", "status", "priority", "assignee", "due_date",
    )
    list_filter = ("kind", "status", "priority")
    search_fields = ("title",)


@admin.register(DesignDecision)
class DesignDecisionAdmin(admin.ModelAdmin):
    list_display = ("title", "project", "category", "engineer", "created_at")
    list_filter = ("category",)


admin.site.register(SpecReview)
admin.site.register(SectionComment)
admin.site.register(ProjectComponent)
admin.site.register(BomLine)
admin.site.register(TaskAttachment)
admin.site.register(Discussion)
admin.site.register(ProjectFile)
admin.site.register(AssistantThread)
admin.site.register(AssistantMessage)

from .models import (
    PrototypeAssemblyStep,
    PrototypeBenchTest,
    PrototypeKit,
    PrototypeKitItem,
)

admin.site.register(PrototypeKit)
admin.site.register(PrototypeKitItem)
admin.site.register(PrototypeAssemblyStep)
admin.site.register(PrototypeBenchTest)
