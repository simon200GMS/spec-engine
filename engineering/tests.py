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


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class FunctionalCadAndPrototypeKitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("kitadmin", "kit@example.com", "pass12345")
        self.client.force_login(self.user)

        # 1. Mechanical fluid product (PuffBubble-like)
        self.mech_product = Product.objects.create(
            title="PuffBubble Functional",
            idea="Passive blow-through bubble cigarette, 16 x 95 mm, 1.2 mm wall, 8 mL reservoir, stainless mesh and silicone check valve.",
            owner=self.user,
            status=Product.Status.COMPLETE,
            product_type=Product.ProductType.MECHANICAL,
        )
        self.mech_spec = Specification.objects.create(product=self.mech_product, target_unit_volume=10000)
        SpecSection.objects.create(
            specification=self.mech_spec,
            key="overview",
            order=0,
            body="Passive blow-through bubble tube 95 x 16 mm, 1.2 mm wall, 8 mL reservoir, 316L stainless mesh, capillary wick rod, food-grade glycerin bubble solution.",
        )
        BillOfMaterialsItem.objects.create(
            specification=self.mech_spec, order=0, component="Tritan Body Tube",
            category="Body", quantity=1, unit_cost=Decimal("0.90"),
        )
        BillOfMaterialsItem.objects.create(
            specification=self.mech_spec, order=1, component="Silicone Mouthpiece Tip",
            category="Seal", quantity=1, unit_cost=Decimal("0.35"),
        )

        # 2. Electronic product
        self.elec_product = Product.objects.create(
            title="Smart Desk Timer",
            idea="ESP32-S3 desk timer with OLED display, tactile buttons, and Li-Po battery.",
            owner=self.user,
            status=Product.Status.COMPLETE,
            product_type=Product.ProductType.ELECTRONIC,
        )

        # 3. Hybrid product
        self.hybrid_product = Product.objects.create(
            title="Smart Water Bottle",
            idea="Insulated 18 mm spout bottle with threaded cap, silicone O-ring, and LED hydration reminder.",
            owner=self.user,
            status=Product.Status.COMPLETE,
            product_type=Product.ProductType.HYBRID,
        )

    def test_functional_cad_helical_threads_oring_airway_and_mating_specs(self):
        import struct
        from . import mechanical_cad as mcad

        params = mcad.default_params_from_project(self.mech_product)
        params["outer_diameter_mm"] = 16.0
        params["length_mm"] = 95.0
        params["include_internal_airway"] = True
        params["check_valve_od_mm"] = 6.0
        params["thread_pitch_mm"] = 1.5

        mating = mcad.get_mating_specs(params)
        self.assertTrue(mating["as568_dash"].startswith("AS568-"))
        self.assertGreater(mating["gland_width_mm"], 0)
        self.assertGreater(mating["gland_depth_mm"], 0)
        self.assertAlmostEqual(mating["oring_squeeze_pct"], 20.0, delta=2.0)
        self.assertEqual(mating["valve_od_mm"], 6.0)
        self.assertAlmostEqual(mating["valve_seat_id_mm"], 6.25, delta=0.05)
        self.assertIn("45° printable trapezoidal", mating["thread_spec"])

        parts = mcad.build_parts(params)
        self.assertEqual(len(parts), 5)
        by_key = {p["key"]: p for p in parts}

        # Body tube has external helical threads + isolated airway -> > 1500 triangles
        self.assertGreater(len(by_key["01_body_tube"]["triangles"]), 1500)
        # Threaded cap has internal helical threads -> > 1000 triangles
        self.assertGreater(len(by_key["02_threaded_cap"]["triangles"]), 1000)
        # Mouthpiece has stepped check-valve seat
        self.assertIn("press-fit seat", by_key["03_mouthpiece"]["notes"])
        # O-ring is marked non-printable (buy off-the-shelf)
        self.assertFalse(by_key["05_oring_seal"]["printable"])

        # Verify valid binary STL structure for every part
        for p in parts:
            stl = mcad.triangles_to_binary_stl(p["triangles"], p["name"])
            tri_count = struct.unpack("<I", stl[80:84])[0]
            self.assertEqual(tri_count, len(p["triangles"]))
            self.assertEqual(len(stl), 84 + 50 * tri_count)

        # Verify container_cap template also builds helical threads cleanly
        params["template_key"] = "container_cap"
        cap_parts = mcad.build_parts(params)
        self.assertEqual(len(cap_parts), 4)
        self.assertGreater(len(cap_parts[0]["triangles"]), 1000)

    def test_prototype_kit_mechanical_electronic_and_hybrid_generation(self):
        from . import mechanical_cad as mcad
        from . import prototype_kit as pkit
        from .models import PrototypeKitItem

        # Mechanical product
        cad_params = mcad.save_params(self.mech_product, {
            "template_key": "tubular_device",
            "outer_diameter_mm": 16.0,
            "length_mm": 95.0,
            "wall_mm": 1.2,
            "target_volume_ml": 8.0,
            "include_internal_airway": True,
            "check_valve_od_mm": 6.0,
        }, user=self.user)
        mating = mcad.get_mating_specs(cad_params)

        mech_kit = pkit.generate_prototype_kit(self.mech_product)
        make_items = list(mech_kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT))
        buy_items = list(mech_kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF))
        self.assertEqual(len(make_items), 4)  # 4 printable parts (O-ring moved to Buy)
        self.assertTrue(all(i.stl_part_key for i in make_items))
        buy_names = " ".join(i.name for i in buy_items)
        self.assertIn(mating["as568_dash"], buy_names)
        self.assertIn("Check Valve", buy_names)
        self.assertIn("316L Stainless", buy_names)
        self.assertIn("Wick Rod", buy_names)
        self.assertIn("Glycerin", buy_names)

        # Verify local hints and URL-encoded supplier links
        oring_item = next(i for i in buy_items if mating["as568_dash"] in i.name)
        self.assertTrue(oring_item.local_hint)
        labels = [l["label"] for l in oring_item.buy_links]
        self.assertIn("Home Depot", labels)
        self.assertIn("Amazon", labels)
        self.assertIn("McMaster-Carr", labels)
        self.assertGreater(pkit.get_kit_stats(mech_kit)["est_total_cost"], Decimal("10.00"))
        self.assertGreaterEqual(mech_kit.assembly_steps.count(), 4)
        self.assertGreaterEqual(mech_kit.bench_tests.count(), 3)

        # Electronic product
        elec_kit = pkit.generate_prototype_kit(self.elec_product)
        elec_buy = list(elec_kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF))
        self.assertGreaterEqual(elec_kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT).count(), 2)
        all_labels = [l["label"] for item in elec_buy for l in item.buy_links]
        self.assertIn("Digi-Key", all_labels)
        self.assertIn("Mouser", all_labels)

        # Hybrid product
        hybrid_kit = pkit.generate_prototype_kit(self.hybrid_product)
        self.assertGreaterEqual(hybrid_kit.items.filter(kind=PrototypeKitItem.Kind.MAKE_3D_PRINT).count(), 4)
        hybrid_buy_names = " ".join(i.name for i in hybrid_kit.items.filter(kind=PrototypeKitItem.Kind.BUY_OFF_SHELF))
        self.assertIn("AS568-", hybrid_buy_names)
        self.assertIn("M2.5", hybrid_buy_names)

    def test_prototype_kit_views_toggles_custom_crud_csv_and_zip_bundle(self):
        import io
        import zipfile
        from .models import PrototypeBenchTest, PrototypeKitItem

        rf = RequestFactory()
        req = rf.get(reverse("engineering:prototype_kit", args=[self.mech_product.pk]))
        req.user = self.user
        resp = eng_views.prototype_kit(req, self.mech_product.pk)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Prototype Build Kit", html)
        self.assertIn("Parts to 3D Print", html)
        self.assertIn("Off-the-Shelf Parts to Buy", html)

        kit = self.mech_product.prototype_kit
        first_item = kit.items.first()
        self.assertFalse(first_item.is_acquired)

        # Toggle item acquired
        r_tog = self.client.post(reverse("engineering:prototype_kit_toggle_item", args=[self.mech_product.pk, first_item.pk]))
        self.assertEqual(r_tog.status_code, 302)
        first_item.refresh_from_db()
        self.assertTrue(first_item.is_acquired)

        # Add custom part
        r_add = self.client.post(reverse("engineering:prototype_kit_add_item", args=[self.mech_product.pk]), {
            "name": "Food-Safe Silicone Grease",
            "kind": PrototypeKitItem.Kind.BUY_OFF_SHELF,
            "standard_spec": "NSF H1 food-grade silicone O-ring lube",
            "qty_for_one": "1 tube",
            "est_proto_cost": "6.49",
            "local_hint": "Home Depot plumbing aisle",
        })
        self.assertEqual(r_add.status_code, 302)
        custom_item = kit.items.filter(name="Food-Safe Silicone Grease", is_custom=True).first()
        self.assertIsNotNone(custom_item)

        # Regenerate preserves custom item
        r_regen = self.client.post(reverse("engineering:prototype_kit_regenerate", args=[self.mech_product.pk]))
        self.assertEqual(r_regen.status_code, 302)
        self.assertTrue(kit.items.filter(pk=custom_item.pk).exists())

        # Delete custom item
        r_del = self.client.post(reverse("engineering:prototype_kit_delete_item", args=[self.mech_product.pk, custom_item.pk]))
        self.assertEqual(r_del.status_code, 302)
        self.assertFalse(kit.items.filter(pk=custom_item.pk).exists())

        # Toggle assembly step
        step = kit.assembly_steps.first()
        r_step = self.client.post(reverse("engineering:prototype_kit_toggle_step", args=[self.mech_product.pk, step.pk]))
        self.assertEqual(r_step.status_code, 302)
        step.refresh_from_db()
        self.assertTrue(step.is_done)

        # Update bench test status & notes
        btest = kit.bench_tests.first()
        r_bt = self.client.post(reverse("engineering:prototype_kit_test_status", args=[self.mech_product.pk, btest.pk]), {
            "status": PrototypeBenchTest.Status.PASS,
            "notes": "Zero leaks after 15 min inverted test",
        })
        self.assertEqual(r_bt.status_code, 302)
        btest.refresh_from_db()
        self.assertEqual(btest.status, PrototypeBenchTest.Status.PASS)
        self.assertIn("Zero leaks", btest.notes)

        # AI Enhance endpoint (graceful fallback on mock provider)
        r_ai = self.client.post(reverse("engineering:prototype_kit_enhance", args=[self.mech_product.pk]))
        self.assertEqual(r_ai.status_code, 302)

        # CSV export
        r_csv = self.client.get(reverse("engineering:prototype_kit_csv", args=[self.mech_product.pk]))
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv["Content-Type"])
        self.assertIn("AS568-", r_csv.content.decode("utf-8"))

        # ZIP bundle includes PROTOTYPE_SHOPPING_LIST.txt and ASSEMBLY_GUIDE.txt
        r_zip = self.client.get(reverse("engineering:mechanical_download_zip", args=[self.mech_product.pk]))
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = zf.namelist()
            self.assertIn("PROTOTYPE_SHOPPING_LIST.txt", names)
            self.assertIn("ASSEMBLY_GUIDE.txt", names)
            self.assertIn("PRINT_SETTINGS.txt", names)
            self.assertIn("assembly.stl", names)
            self.assertIn("AS568-", zf.read("PROTOTYPE_SHOPPING_LIST.txt").decode("utf-8"))
@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"}, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class PrototypeKitSafetyGateIntegrationTests(TestCase):
    """Verify Prototype Build Kit pulls in hazard-specific safety hardware & misuse bench tests."""

    def setUp(self):
        self.user = User.objects.create_superuser("pk_safety_user", "pk_safety@example.com", "pw")

    def test_electronic_kids_toy_gets_choke_and_thermal_safety_tests_and_hardware(self):
        from . import prototype_kit as pkit

        toy = Product.objects.create(
            title="Smart Toddler Cube",
            idea="An educational kids toy cube for toddlers with magnetic blocks and a USB-C rechargeable lithium battery.",
            owner=self.user,
            product_type=Product.ProductType.ELECTRONIC,
            product_type_override=True,
            status=Product.Status.COMPLETE,
        )
        Specification.objects.create(
            product=toy, currency="USD", target_unit_volume=5000, provider="mock", model_name="mock"
        )
        kit = pkit.generate_prototype_kit(toy)
        test_names = [t.name for t in kit.bench_tests.all()]
        buy_names = [i.name for i in kit.items.filter(kind="buy_off_shelf")]

        self.assertTrue(any("Choke-Tube" in n for n in test_names), f"Missing choke test in {test_names}")
        self.assertTrue(any("Battery Thermal" in n for n in test_names), f"Missing thermal test in {test_names}")
        self.assertTrue(any("Safety Screws" in n for n in buy_names), f"Missing child safety screws in {buy_names}")
        self.assertTrue(any("BMS" in n for n in buy_names), f"Missing BMS in {buy_names}")

        # Verify Prototype Kit view renders the Safety & Misuse-Prevention Gate panel
        req = RequestFactory().get(reverse("engineering:prototype_kit", args=[toy.pk]))
        req.user = self.user
        resp = eng_views.prototype_kit(req, toy.pk)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Safety &amp; Misuse-Prevention Gate", html)
        self.assertIn("Small-Parts Choke-Tube Compliance", html)

    def test_spring_loaded_mechanism_gets_pinch_point_bench_test(self):
        from . import prototype_kit as pkit

        mech = Product.objects.create(
            title="Folding Spring Latch",
            idea="A spring-loaded folding mechanical hinge latch with trigger release. No electronics.",
            owner=self.user,
            product_type=Product.ProductType.MECHANICAL,
            product_type_override=True,
            status=Product.Status.COMPLETE,
        )
        kit = pkit.generate_prototype_kit(mech)
        test_names = [t.name for t in kit.bench_tests.all()]
        self.assertTrue(any("Pinch-Point" in n for n in test_names), f"Missing pinch test in {test_names}")
