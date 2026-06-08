from django.contrib import admin

from .models import (
    BillOfMaterialsItem,
    ClarifyingQuestion,
    CostLineItem,
    Feature,
    Product,
    Specification,
    SpecSection,
)


class ClarifyingQuestionInline(admin.TabularInline):
    model = ClarifyingQuestion
    extra = 0


class SpecSectionInline(admin.StackedInline):
    model = SpecSection
    extra = 0


class FeatureInline(admin.TabularInline):
    model = Feature
    extra = 0


class BOMInline(admin.TabularInline):
    model = BillOfMaterialsItem
    extra = 0


class CostLineInline(admin.TabularInline):
    model = CostLineItem
    extra = 0


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("__str__", "status", "created_at", "updated_at")
    list_filter = ("status",)
    search_fields = ("title", "idea")
    inlines = [ClarifyingQuestionInline]


@admin.register(Specification)
class SpecificationAdmin(admin.ModelAdmin):
    list_display = ("product", "status", "provider", "model_name", "revision", "generated_at")
    list_filter = ("status", "provider")
    inlines = [SpecSectionInline, FeatureInline, BOMInline, CostLineInline]
