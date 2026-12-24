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
class SafetyMisuseGateTests(TestCase):
    """Tests for the universal Safety & Misuse-Prevention Gate across all 5 hazard classes."""

    def setUp(self):
        self.user = User.objects.create_user(username="safety_tester", password="pw")
        self.rf = RequestFactory()

    def test_bubble_cigarette_triggers_mouth_aspiration_and_chemical_leak(self):
        from .services.safety_gate import analyze_product_safety, evaluate_spec_safety

        p = Product.objects.create(
            title="BubbleCig",
            idea="A cigarette-shaped pocket bubble solution blower you puff with your lips to blow soap bubbles. No electronics.",
            owner=self.user,
        )
        analysis = analyze_product_safety(p)
        keys = set(analysis["hazard_keys"])
        self.assertIn("mouth_fluid_aspiration", keys)
        self.assertIn("chemical_skin_leak", keys)
        self.assertNotIn("battery_thermal_electrical", keys)

        # Naive spec without anti-inhale valve or isolated airway must FAIL
        naive_spec = (
            "The user puts the cigarette tube to their lips and blows through the soap liquid chamber "
            "to create bubbles from the open nozzle. Includes an inhalation end cap."
        )
        ev_fail = evaluate_spec_safety(p, naive_spec)
        self.assertEqual(ev_fail["status"], "fail")
        self.assertGreater(ev_fail["critical_missing_count"], 0)

        # Safe spec with all physical safeguards must PASS
        safe_spec = (
            "Blow-only design (do not inhale). Features a food-grade silicone duckbill one-way "
            "anti-inhale check valve, a physically isolated coaxial airway separated from the liquid "
            "reservoir, FDA 21 CFR food-grade Tritan & silicone mouth surfaces, double-barrier "
            "AS568 silicone O-ring seal with positive-stop threaded cap, spill-resistant refill port, "
            "and non-toxic skin- and eye-safe bubble solution with SDS documentation."
        )
        ev_pass = evaluate_spec_safety(p, safe_spec)
        self.assertEqual(ev_pass["status"], "pass")
        self.assertEqual(ev_pass["missing_count"], 0)

    def test_triggers_child_battery_and_mechanical_pinch_hazards(self):
        from .services.safety_gate import analyze_product_safety

        kids_toy = Product.objects.create(
            title="Tixxo Cube",
            idea="An educational kids toy cube for toddlers aged 3+ with magnetic tiles and a rechargeable lithium battery.",
            owner=self.user,
        )
        kids_keys = set(analyze_product_safety(kids_toy)["hazard_keys"])
        self.assertIn("child_choking_ingestion", kids_keys)
        self.assertIn("battery_thermal_electrical", kids_keys)

        elec_gadget = Product.objects.create(
            title="Heated Mug",
            idea="USB-C rechargeable heated travel mug with ESP32 microcontroller and Li-Po battery pack.",
            owner=self.user,
        )
        elec_keys = set(analyze_product_safety(elec_gadget)["hazard_keys"])
        self.assertIn("battery_thermal_electrical", elec_keys)

        spring_mech = Product.objects.create(
            title="Spring Clamp",
            idea="A spring-loaded folding mechanical trigger latch with pressurized piston release. No electronics.",
            owner=self.user,
        )
        spring_keys = set(analyze_product_safety(spring_mech)["hazard_keys"])
        self.assertIn("mechanical_pinch_pressure", spring_keys)
        self.assertNotIn("battery_thermal_electrical", spring_keys)

    def test_safety_prompt_block_injected_into_intake_spec_and_ai_fix(self):
        from unittest.mock import patch
        from .services.generator import build_specification, fix_specification_issues
        from .services.intake import generate_clarifying_questions

        p = Product.objects.create(
            title="SmokeFree Bubbles",
            idea="A cigarette-shaped bubble solution tube you blow through your mouth to make bubbles.",
            owner=self.user,
        )

        captured_prompts = []

        class SpyProvider:
            name = "spy"
            model_name = "spy-v1"

            def generate_questions(self, idea, safety_block=""):
                from . import prompts
                full = prompts.intake_user_prompt(idea, safety_block=safety_block)
                captured_prompts.append(("intake", safety_block, full))
                return [{"question": "How will accidental inhalation be prevented?", "helptext": "Safety first."}]

            def generate_specification(self, idea, qa_pairs, volume, safety_block=""):
                from . import prompts
                full = prompts.spec_user_prompt(idea, qa_pairs, volume, safety_block=safety_block)
                captured_prompts.append(("spec", safety_block, full))
                return {
                    "title": "SmokeFree Bubbles",
                    "currency": "USD",
                    "target_unit_volume": 10000,
                    "sections": {
                        "overview": "Passive blow-through cigarette-shaped bubble tube (no electronics).",
                        "hardware_requirements": "Open liquid tube 95 x 16 mm with 1.2 mm wall and 5 mL bubble solution.",
                        "compliance": "General consumer safety.",
                    },
                    "features": [{"name": "Blow bubbles", "description": "Produces bubbles", "priority": "must"}],
                    "bom": [{"component": "Tube body", "description": "Plastic tube", "category": "Enclosure", "quantity": 1, "unit_cost": 0.40}],
                    "cost_lines": [{"label": "Assembly", "category": "assembly", "basis": "per_unit", "amount": 0.25}],
                }

        spy = SpyProvider()
        with patch("specs.services.intake.get_provider", return_value=spy), \
             patch("specs.services.generator.get_provider", return_value=spy):
            generate_clarifying_questions(p)
            spec = build_specification(p)
            # Validator must have flagged missing anti-inhale / safety safeguards
            self.assertIn("safety", spec.validation_report)
            self.assertEqual(spec.validation_report["safety"]["status"], "fail")
            safety_checks = [
                c for c in spec.validation_report["checks"]
                if c["category"] == "Safety & Misuse-Prevention"
            ]
            self.assertTrue(any(c["severity"] == "fail" for c in safety_checks))

            # Now run AI Fix and verify missing safeguards are injected into the fix prompt
            fix_specification_issues(p)

        self.assertEqual(len(captured_prompts), 3)
        # 1. Intake prompt
        self.assertEqual(captured_prompts[0][0], "intake")
        self.assertIn("MANDATORY SAFETY & MISUSE-PREVENTION DESIGN BRIEF", captured_prompts[0][2])
        self.assertIn("One-Way Anti-Inhale Check Valve", captured_prompts[0][2])
        # 2. Spec prompt
        self.assertEqual(captured_prompts[1][0], "spec")
        self.assertIn("MANDATORY SAFETY & MISUSE-PREVENTION DESIGN BRIEF", captured_prompts[1][2])
        self.assertIn("Physically Isolated Airway", captured_prompts[1][2])
        # 3. AI Fix prompt
        self.assertEqual(captured_prompts[2][0], "spec")
        self.assertIn("CURRENTLY MISSING SAFEGUARDS THAT MUST BE ADDED", captured_prompts[2][2])
        self.assertIn("One-Way Anti-Inhale Check Valve", captured_prompts[2][2])


class Product5RegressionTests(TestCase):
    """Regressions from the live Product #5 (bubble cigarette) end-to-end test."""

    P5_OVERVIEW = (
        "Passive mechanical blow-only bubble cigarette with no batteries and no electronics. "
        "Overall body: 100 mm long × 11 mm OD, 1.2 mm PP wall, 8.6 mm inner bore."
    )
    P5_HW = (
        "Reservoir ~3.2 mL gross / 1.2 mL working fill. Isolated internal airway: 85 mm PTFE "
        "inner tube (3 × 2 mm) feeding a silicone duckbill anti-inhale check valve ~7 mm. "
        "20-410 child-resistant cap with AS568-013 O-ring seal. Children must not drink the solution."
    )
    P5_MFG = "Retail pack includes one 10 mL refill sachet of bubble solution."

    def setUp(self):
        self.user = User.objects.create_user(username="p5_tester", password="pw")

    def _make(self, idea, sections, **kw):
        p = Product.objects.create(title="Bubble Cigarette", idea=idea, owner=self.user, **kw)
        s = Specification.objects.create(product=p, target_unit_volume=10000)
        for i, (k, b) in enumerate(sections.items()):
            SpecSection.objects.create(specification=s, key=k, order=i, body=b)
        return p, s

    def test_geometry_parser_prefers_outer_body_and_working_fill(self):
        from .services.validator import extract_geometry_from_spec

        p, s = self._make(
            "A cigarette bubble solution product you blow through to make bubbles.",
            {"overview": self.P5_OVERVIEW, "hardware_requirements": self.P5_HW,
             "manufacturing_requirements": self.P5_MFG},
            product_type=Product.ProductType.MECHANICAL,
        )
        geo = extract_geometry_from_spec(s)
        self.assertEqual(geo["od_mm"], 11.0)
        self.assertEqual(geo["length_mm"], 100.0)
        self.assertEqual(geo["wall_mm"], 1.2)
        self.assertIsNotNone(geo["claimed_ml"])
        self.assertLessEqual(geo["claimed_ml"], 3.2)
        self.assertEqual(geo["claimed_ml"], 1.2)

        report = validate_specification(s)
        geo_checks = [c for c in report["checks"] if c["category"] == "Geometry & Physics"]
        self.assertTrue(geo_checks)
        self.assertFalse([c for c in geo_checks if c["severity"] == "fail"], geo_checks)
        self.assertIn("geo_volume_ok", {c["id"] for c in geo_checks})

    def test_geometry_parser_handles_od_first_order_and_inner_tube_before_body(self):
        from .services.validator import extract_geometry_from_spec

        p, s = self._make("bubble tube", {
            "overview": "Air path uses an 85 mm PTFE inner tube (4 × 85 mm). Body 11 mm OD × 100 mm long, 1.2 mm wall. 3.2 mL reservoir; 10 mL refill bottle.",
        })
        geo = extract_geometry_from_spec(s)
        self.assertEqual(geo["od_mm"], 11.0)
        self.assertEqual(geo["length_mm"], 100.0)
        self.assertEqual(geo["claimed_ml"], 3.2)

    def test_passive_child_resistant_product_has_no_battery_compartment_requirement(self):
        from .services.safety_gate import analyze_product_safety, evaluate_spec_safety, get_safety_hardware_items

        text = self.P5_OVERVIEW + "\n" + self.P5_HW + "\n" + self.P5_MFG
        p, s = self._make(
            "A cigarette bubble solution product.",
            {"overview": self.P5_OVERVIEW, "hardware_requirements": self.P5_HW,
             "manufacturing_requirements": self.P5_MFG, "software_requirements": "No firmware (battery-free)."},
            product_type=Product.ProductType.MECHANICAL,
        )
        analysis = analyze_product_safety(p, spec_text=text)
        self.assertIn("child_choking_ingestion", analysis["hazard_keys"])
        self.assertFalse(analysis["has_battery_or_electronics"])
        child = next(h for h in analysis["triggered"] if h["key"] == "child_choking_ingestion")
        self.assertNotIn("Screw-Secured Battery Compartment", [x["title"] for x in child["safeguards"]])
        self.assertNotIn("battery_thermal_electrical", analysis["hazard_keys"])

        ev = evaluate_spec_safety(p, text)
        self.assertFalse(any("Battery Compartment" in m for m in ev.get("missing_items", [])), ev.get("missing_items"))
        report = validate_specification(s)
        self.assertFalse(any("Battery Compartment" in c["title"] for c in report["checks"]), report["checks"])

        hw_names = [i["name"] for i in get_safety_hardware_items(analysis)]
        self.assertFalse(any("Battery Door" in n or "Safety Screws" in n for n in hw_names), hw_names)

    def test_electronic_kids_toy_with_button_cell_still_requires_battery_compartment(self):
        from .services.safety_gate import analyze_product_safety, evaluate_spec_safety, get_safety_hardware_items

        idea = "An educational kids toy cube for toddlers with a CR2032 button cell and lights."
        p, s = self._make(idea, {"overview": idea}, product_type=Product.ProductType.ELECTRONIC)
        analysis = analyze_product_safety(p, spec_text=idea)
        self.assertTrue(analysis["has_battery_or_electronics"])
        child = next(h for h in analysis["triggered"] if h["key"] == "child_choking_ingestion")
        self.assertIn("Screw-Secured Battery Compartment", [x["title"] for x in child["safeguards"]])
        ev = evaluate_spec_safety(p, idea)
        self.assertTrue(any("Screw-Secured Battery Compartment" in m for m in ev.get("missing_items", [])))
        hw_names = [i["name"] for i in get_safety_hardware_items(analysis)]
        self.assertTrue(any("Safety Screws" in n for n in hw_names), hw_names)

    def _spy(self, payload, completion=None):
        calls = {"completion": 0}

        class SpyProvider:
            name = "spy"
            model_name = "spy-v1"

            def generate_specification(self, idea, qa_pairs, volume, safety_block=""):
                return payload

            def generate_features_and_bom(self, idea, spec_summary, volume, need_features=True, need_bom=True):
                calls["completion"] += 1
                return completion or {}

        return SpyProvider(), calls

    def _sections(self):
        return {
            "overview": self.P5_OVERVIEW,
            "hardware_requirements": self.P5_HW,
            "manufacturing_requirements": self.P5_MFG,
        }

    def test_spec_saving_accepts_alternate_feature_and_bom_keys(self):
        from unittest.mock import patch
        from .services.generator import build_specification

        payload = {
            "title": "Bubble Cigarette",
            "sections": self._sections(),
            "key_features": [
                {"feature": "Blow-only bubbles", "description": "One-way valve", "priority": "must"},
                "Child-resistant cap: 20-410 CR closure",
            ],
            "bill_of_materials": [
                {"name": "PP outer body tube", "qty": 1, "unit_cost_usd": "$0.18", "category": "Housing"},
                {"part": "Silicone duckbill check valve", "quantity": 1, "cost": 0.07},
                {"component": "10 mL refill sachet", "quantity": 1, "unit_cost": 0.05},
            ],
            "cost_breakdown": [{"name": "Assembly", "category": "assembly", "basis": "per_unit", "cost": 0.12}],
        }
        spy, calls = self._spy(payload)
        p = Product.objects.create(title="", idea="cigarette bubble solution", owner=self.user)
        with patch("specs.services.generator.get_provider", return_value=spy):
            spec = build_specification(p)
        self.assertEqual(spec.features.count(), 2)
        self.assertEqual(spec.bom_items.count(), 3)
        self.assertEqual(spec.cost_lines.count(), 1)
        self.assertEqual(spec.bom_unit_cost, Decimal("0.30"))
        self.assertEqual(calls["completion"], 0)

    def test_spec_missing_features_and_bom_triggers_completion_call(self):
        from unittest.mock import patch
        from .services.generator import build_specification

        # Simulates a truncated response: sections present, trailing arrays lost.
        payload = {"title": "Bubble Cigarette", "sections": self._sections(), "_truncated": True}
        completion = {
            "features": [{"name": f"Feature {i}", "description": "d", "priority": "must"} for i in range(8)],
            "bom": [
                {"component": "PP outer body tube 11 x 100 mm", "quantity": 1, "unit_cost": 0.18},
                {"component": "Silicone duckbill check valve", "quantity": 1, "unit_cost": 0.07},
            ],
            "cost_lines": [{"label": "Assembly", "category": "assembly", "basis": "per_unit", "amount": 0.12}],
        }
        spy, calls = self._spy(payload, completion)
        p = Product.objects.create(title="", idea="cigarette bubble solution", owner=self.user)
        with patch("specs.services.generator.get_provider", return_value=spy):
            spec = build_specification(p)
        self.assertEqual(calls["completion"], 1)
        self.assertEqual(spec.features.count(), 8)
        self.assertEqual(spec.bom_items.count(), 2)
        self.assertGreater(spec.bom_unit_cost, Decimal("0"))

    def test_spec_generation_token_budget_and_prompt_require_features_and_bom(self):
        from .llm import base
        from . import prompts

        self.assertGreaterEqual(base.SPEC_MAX_TOKENS, 16000)
        self.assertIn("NON-EMPTY", prompts.SPEC_SYSTEM)
        self.assertLess(prompts.SPEC_SYSTEM.index('"features"'), prompts.SPEC_SYSTEM.index('"sections"'))
