from django.contrib import admin

from .models import (
    RFQ,
    Award,
    DFMFinding,
    DFMReview,
    Quote,
    QuoteLine,
    RFQInvitation,
    RFQLine,
)


class RFQLineInline(admin.TabularInline):
    model = RFQLine
    extra = 0


class InvitationInline(admin.TabularInline):
    model = RFQInvitation
    extra = 0


@admin.register(RFQ)
class RFQAdmin(admin.ModelAdmin):
    list_display = ("title", "project", "status", "line_count", "created_at")
    list_filter = ("status",)
    inlines = [RFQLineInline, InvitationInline]


class QuoteLineInline(admin.TabularInline):
    model = QuoteLine
    extra = 0


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    list_display = ("rfq", "supplier_org", "status", "lead_time_days", "total_unit_cost")
    list_filter = ("status",)
    inlines = [QuoteLineInline]


class FindingInline(admin.TabularInline):
    model = DFMFinding
    extra = 0


@admin.register(DFMReview)
class DFMReviewAdmin(admin.ModelAdmin):
    list_display = ("project", "manufacturer_org", "status", "open_findings", "created_at")
    list_filter = ("status",)
    inlines = [FindingInline]


admin.site.register(Award)
admin.site.register(RFQInvitation)
admin.site.register(DFMFinding)
