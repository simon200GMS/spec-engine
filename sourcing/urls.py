from django.urls import path

from . import views

app_name = "sourcing"

urlpatterns = [
    # Vendor portal (supplier / manufacturer)
    path("vendor/", views.vendor_inbox, name="vendor_inbox"),
    path("vendor/rfq/<int:rfq_id>/quote/", views.quote_edit, name="quote_edit"),

    # Project-scoped sourcing
    path("p/<int:pk>/sourcing/", views.rfq_list, name="rfq_list"),
    path("p/<int:pk>/sourcing/create/", views.rfq_create, name="rfq_create"),
    path("p/<int:pk>/sourcing/<int:rfq_id>/", views.rfq_detail, name="rfq_detail"),
    path("p/<int:pk>/sourcing/<int:rfq_id>/invite/", views.rfq_invite, name="rfq_invite"),
    path("p/<int:pk>/sourcing/<int:rfq_id>/award/", views.rfq_award, name="rfq_award"),
    path("p/<int:pk>/sourcing/<int:rfq_id>/ai/", views.rfq_ai_compare, name="rfq_ai_compare"),

    # DFM
    path("p/<int:pk>/dfm/", views.dfm_list, name="dfm_list"),
    path("p/<int:pk>/dfm/request/", views.dfm_request, name="dfm_request"),
    path("p/<int:pk>/dfm/<int:review_id>/finding/", views.dfm_add_finding, name="dfm_add_finding"),
    path("p/<int:pk>/dfm/finding/<int:finding_id>/resolve/", views.dfm_resolve_finding, name="dfm_resolve_finding"),
    path("p/<int:pk>/dfm/<int:review_id>/update/", views.dfm_update_review, name="dfm_update_review"),
    path("p/<int:pk>/dfm/<int:review_id>/attachment/", views.dfm_download_attachment, name="dfm_download_attachment"),

    # Manufacturer / Supplier CRUD
    path("p/<int:pk>/manufacturers/add/", views.manufacturer_create, name="manufacturer_create"),
    path("p/<int:pk>/manufacturers/<int:org_id>/edit/", views.manufacturer_update, name="manufacturer_update"),
    path("p/<int:pk>/manufacturers/<int:org_id>/delete/", views.manufacturer_delete, name="manufacturer_delete"),
]
