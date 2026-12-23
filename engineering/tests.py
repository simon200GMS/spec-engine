"""Tests for Review 1-11 ordering, Mechanical Mode, Manufacturer CRUD, and Mechanical CAD."""

import io
import struct
import zipfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from accounts.models import Organization
from specs.models import (
    BillOfMaterialsItem,
    CostLineItem,
    Feature,
    Product,
    Specification,
    SpecSection,
)

from . import mechanical_cad as mcad
from . import views as eng_views

User = get_user_model()


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class MechanicalWorkspaceAndCadTests(TestCase):
    def setUp(self):
        self.rf = RequestFactory()
        self.user = User.objects.create_superuser("engadmin", "eng@example.com", "pass12345")
        self.client.force_login(self.user)

        self.product = Product.objects.create(
            title="PuffBubble",
            idea="Passive blow-through bubble cigarette, 95 x 9 mm, 1.2 mm wall, 10 mL reservoir.",
            owner=self.user,
            status=Product.Status.COMPLETE,
            product_type=Product.ProductType.MECHANICAL,
        )
        self.spec = Specification.objects.create(product=self.product, target_unit_volume=10000)
        for idx, (key, _) in enumerate(SpecSection.Key.choices):
            SpecSection.objects.create(
                specification=self.spec,
                key=key,
                order=idx,
                body=f"Content for {key}. 95 x 9 mm tube with 1.2 mm wall and 10 mL reservoir.",
            )
        Feature.objects.create(specification=self.spec, order=0, name="Bubble nozzle", priority="must")
        BillOfMaterialsItem.objects.create(
            specification=self.spec, order=0, component="Tritan Tube",
            category="Body", quantity=1, unit_cost=Decimal("0.90"),
        )
        CostLineItem.objects.create(
            specification=self.spec, order=0, label="Injection Tooling",
            category="tooling", basis="one_time", amount=Decimal("29500.00"),
        )

    def test_review_tab_renders_sections_1_to_11_in_order(self):
        req = self.rf.get(reverse("engineering:review", args=[self.product.pk]))
        req.user = self.user
        resp = eng_views.review(req, self.product.pk)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        markers = [
            "1. Product Overview",
            "2. Target Customer",
            "3. Features List",
            "4. User Flow",
            "5. Hardware Requirements",
            "6. Software Requirements",
            "7. Manufacturing Cost",
            "8. Bill of Materials",
            "9. Compliance",
            "10. Prototype Requirements",
            "11. Manufacturing Requirements",
        ]
        positions = [html.index(m) for m in markers]
        self.assertEqual(positions, sorted(positions), "Review sections must appear in exact 1..11 order")
        self.assertNotIn("⚙ Firmware", html)
        self.assertNotIn("⬛ PCB", html)
        self.assertIn("Mechanical CAD / 3D Print", html)

    def test_manufacturer_crud_and_dfm_notes_attachment(self):
        add_resp = self.client.post(
            reverse("sourcing:manufacturer_create", args=[self.product.pk]),
            {"name": "Shenzhen Tritan Molders", "kind": "manufacturer", "country": "China", "specialty": "Tritan injection"},
        )
        self.assertEqual(add_resp.status_code, 302)
        org = Organization.objects.get(name="Shenzhen Tritan Molders")
        self.assertEqual(org.country, "China")

        self.client.post(
            reverse("sourcing:manufacturer_update", args=[self.product.pk, org.pk]),
            {"name": "Dongguan Tritan Molders", "country": "China", "contact": "sales@dtm.cn"},
        )
        org.refresh_from_db()
        self.assertEqual(org.name, "Dongguan Tritan Molders")

        self.client.post(reverse("sourcing:manufacturer_delete", args=[self.product.pk, org.pk]))
        self.assertFalse(Organization.objects.filter(pk=org.pk).exists())

    def test_mechanical_cad_generates_valid_stl_scad_svg_and_zip(self):
        for tpl in ("tubular_device", "container_cap", "handheld_mechanical"):
            params = {
                "template_key": tpl,
                "mode": "print_3d",
                "outer_diameter_mm": 16.0,
                "length_mm": 95.0,
                "wall_mm": 1.2,
                "target_volume_ml": 8.0,
                "print_clearance_mm": 0.25,
                "draft_angle_deg": 1.5,
            }
            parts = mcad.build_parts(params)
            self.assertGreaterEqual(len(parts), 4)
            for p in parts:
                stl = mcad.triangles_to_binary_stl(p["triangles"], p["name"])
                tri_count = struct.unpack("<I", stl[80:84])[0]
                self.assertGreaterEqual(tri_count, 12)
                self.assertEqual(len(stl), 84 + 50 * tri_count)

        # Verify rendered CAD page and all binary/text download endpoints
        req_page = self.rf.get(reverse("engineering:enclosure", args=[self.product.pk]))
        req_page.user = self.user
        r_page = eng_views.enclosure(req_page, self.product.pk)
        self.assertEqual(r_page.status_code, 200)
        self.assertIn("Mechanical CAD", r_page.content.decode("utf-8"))

        r_stl = self.client.get(reverse("engineering:mechanical_part_stl", args=[self.product.pk, "01_body_tube"]))
        self.assertEqual(r_stl.status_code, 200)
        self.assertGreater(len(r_stl.content), 1000)

        r_asm = self.client.get(reverse("engineering:mechanical_part_stl", args=[self.product.pk, "assembly"]))
        self.assertEqual(r_asm.status_code, 200)
        self.assertGreater(len(r_asm.content), 5000)

        r_scad = self.client.get(reverse("engineering:mechanical_download_scad", args=[self.product.pk]))
        self.assertEqual(r_scad.status_code, 200)
        self.assertIn(b"module body_tube()", r_scad.content)

        r_svg = self.client.get(reverse("engineering:mechanical_drawing_svg", args=[self.product.pk]))
        self.assertEqual(r_svg.status_code, 200)
        self.assertIn(b"<svg", r_svg.content)

        r_zip = self.client.get(reverse("engineering:mechanical_download_zip", args=[self.product.pk]))
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
            names = set(zf.namelist())
            self.assertIn("assembly.stl", names)
            self.assertIn("assembly.scad", names)
            self.assertIn("drawing_2d.svg", names)
            self.assertIn("PRINT_SETTINGS.txt", names)
            self.assertIn("parts/01_body_tube.stl", names)
