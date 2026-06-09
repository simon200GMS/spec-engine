from django.contrib import admin

from .models import (
    ComplianceItem,
    LaunchItem,
    ProductionOrder,
    PrototypeBuild,
    TestResult,
)


@admin.register(ComplianceItem)
class ComplianceItemAdmin(admin.ModelAdmin):
    list_display = ("regime", "project", "market", "status")
    list_filter = ("status", "market")


class TestInline(admin.TabularInline):
    model = TestResult
    extra = 0


@admin.register(PrototypeBuild)
class PrototypeBuildAdmin(admin.ModelAdmin):
    list_display = ("project", "phase", "status", "tests_passed", "tests_total")
    list_filter = ("phase", "status")
    inlines = [TestInline]


@admin.register(ProductionOrder)
class ProductionOrderAdmin(admin.ModelAdmin):
    list_display = ("__str__", "project", "manufacturer_org", "quantity", "status", "total_cost")
    list_filter = ("status",)


admin.site.register(LaunchItem)
