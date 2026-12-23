"""Tests for SpecForge bug fixes, Engineering Validator, and mechanical product mode."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from . import views as spec_views
from .models import (
    BillOfMaterialsItem,
    ClarifyingQuestion,
    CostLineItem,
    Feature,
    Product,
    Specification,
    SpecSection,
)
from .services.validator import detect_product_type, validate_specification

User = get_user_model()


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class ValidatorAndEditAnswersTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()
        self.user = User.objects.create_superuser("admin", "admin@example.com", "pass12345")
        self.client.force_login(self.user)

        self.product = Product.objects.create(
            title="PuffBubble",
            idea="A passive blow-through quit-smoking bubble cigarette with no electronics.",
            owner=self.user,
            status=Product.Status.COMPLETE,
        )
        ClarifyingQuestion.objects.create(
            product=self.product,
            order=1,
            question="Target size?",
            answer="Cigarette-sized 95 x 9 mm",
        )
        self.spec = Specification.objects.create(
            product=self.product,
            target_unit_volume=10000,
            revision=2,
        )
        SpecSection.objects.create(
            specification=self.spec,
            key="overview",
            order=0,
            body="Passive design with no electronics. Blow-through bubble cigarette, 95 x 9 mm tube with 1.2 mm wall and 10 mL reservoir.",
        )
        SpecSection.objects.create(
            specification=self.spec,
            key="hardware_requirements",
            order=3,
            body="Tritan TX2001 body tube (95 x 9 mm, 1.2 mm wall). Inhalation end mouthpiece on base end; screw-off fill cap on base end. Solid 3 mm PP wick rod delivers 8 mL lasting 5 minutes.",
        )
        SpecSection.objects.create(
            specification=self.spec,
            key="software_requirements",
            order=4,
            body="No firmware or software required (purely mechanical).",
        )
        SpecSection.objects.create(
            specification=self.spec,
            key="manufacturing_requirements",
            order=7,
            body="6-mold injection tooling. Both mouthpiece and fill cap mount at the base end.",
        )
        Feature.objects.create(specification=self.spec, order=0, name="Bubble output", priority="must")
        BillOfMaterialsItem.objects.create(
            specification=self.spec, order=0, component="Tritan Body Tube",
            category="Housing", quantity=1, unit_cost=Decimal("0.85"),
        )
        BillOfMaterialsItem.objects.create(
            specification=self.spec, order=1, component="Silicone O-Ring",
            category="Seal", quantity=1, unit_cost=Decimal("0.12"),
        )
        BillOfMaterialsItem.objects.create(
            specification=self.spec, order=2, component="12-unit retail display tray",
            description="Countertop 12-unit tray", category="Packaging", quantity=1, unit_cost=Decimal("0.72"),
        )
        BillOfMaterialsItem.objects.create(
            specification=self.spec, order=3, component="48-unit master carton",
            description="Corrugated 48-unit master carton", category="Packaging", quantity=1, unit_cost=Decimal("1.85"),
        )
        CostLineItem.objects.create(
            specification=self.spec, order=0, label="Assembly", category="assembly",
            basis="per_unit", amount=Decimal("0.50"),
        )

    def test_detects_mechanical_product_type(self):
        self.assertEqual(detect_product_type(self.spec), Product.ProductType.MECHANICAL)

    def test_validator_catches_puffbubble_volume_consistency_and_bom_bugs(self):
        self.product.product_type = Product.ProductType.MECHANICAL
        self.product.save(update_fields=["product_type"])

        report = validate_specification(self.spec)
        self.assertEqual(report["status"], "fail")
        ids = {c["id"]: c for c in report["checks"]}

        self.assertIn("geo_impossible_volume", ids)
        self.assertEqual(ids["geo_impossible_volume"]["severity"], "fail")
        self.assertAlmostEqual(report["geometry"]["max_internal_volume_ml"], 3.25, places=1)

        self.assertIn("consistency_blow_vs_inhale", ids)
        self.assertIn("consistency_end_collision", ids)
        self.assertIn("physics_wick_flow_rate", ids)
        self.assertIn("bom_pack_overcount", ids)
        self.assertAlmostEqual(report["bom_math"]["overstatement"], 2.47, places=2)

    def test_edit_answers_no_longer_dead_end(self):
        req_def = self.rf.get(reverse("specs:product_detail", args=[self.product.pk]))
        req_def.user = self.user
        r_default = spec_views.product_detail(req_def, self.product.pk)
        self.assertEqual(r_default.status_code, 302)

        req_edit = self.rf.get(reverse("specs:product_detail", args=[self.product.pk]) + "?edit=1")
        req_edit.user = self.user
        r_edit = spec_views.product_detail(req_edit, self.product.pk)
        self.assertEqual(r_edit.status_code, 200)
        html = r_edit.content.decode("utf-8")
        self.assertIn("Cigarette-sized 95 x 9 mm", html)
        self.assertIn("Editing saved answers for Revision 2", html)

    def test_spec_detail_shows_validation_panel_and_edit_link(self):
        req = self.rf.get(reverse("specs:spec_detail", args=[self.product.pk]))
        req.user = self.user
        resp = spec_views.spec_detail(req, self.product.pk)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("?edit=1", html)
        self.assertIn("Engineering Validation", html)
        self.assertIn("Physically impossible reservoir volume", html)
