"""Generation step: produce and persist the full specification for a product."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..llm import get_provider
from ..models import (
    BillOfMaterialsItem,
    CostLineItem,
    Feature,
    Product,
    SpecRevisionSnapshot,
    Specification,
    SpecSection,
)
from ..prompts import SECTION_KEYS
from .safety_gate import build_safety_prompt_block, evaluate_spec_safety
from .validator import detect_product_type, validate_specification

_VALID_PRIORITIES = {c[0] for c in Feature.Priority.choices}
_VALID_BASES = {c[0] for c in CostLineItem.Basis.choices}
_VALID_COST_CATEGORIES = {c[0] for c in CostLineItem.Category.choices}


_FEATURE_KEYS = ("features", "key_features", "product_features", "feature_list", "features_list")
_BOM_KEYS = (
    "bom", "bom_items", "bill_of_materials", "bill_of_material", "BOM",
    "materials", "bom_lines", "components",
)
_COST_KEYS = (
    "cost_lines", "cost_breakdown", "manufacturing_cost_breakdown",
    "manufacturing_costs", "costs", "cost_items",
)


def _as_list(value) -> list:
    """Coerce list / dict-of-items / newline string into a list."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("name", k)
                item.setdefault("component", k)
                out.append(item)
            elif isinstance(v, (str, int, float)):
                out.append({"name": str(k), "component": str(k), "description": str(v)})
        return out
    if isinstance(value, str):
        return [ln.strip(" -*\t") for ln in value.splitlines() if ln.strip(" -*\t")]
    return []


def _pick_list(data: dict, keys: tuple[str, ...]) -> list:
    if not isinstance(data, dict):
        return []
    for container in (data, data.get("outputs"), data.get("specification"), data.get("spec")):
        if not isinstance(container, dict):
            continue
        for k in keys:
            items = _as_list(container.get(k))
            if items:
                return items
    return []


def _norm_feature(f) -> dict | None:
    if isinstance(f, str):
        name, _, desc = f.partition(":")
        return {"name": name.strip(), "description": desc.strip(), "priority": "must"} if name.strip() else None
    if not isinstance(f, dict):
        return None
    name = f.get("name") or f.get("feature") or f.get("title") or f.get("feature_name") or ""
    desc = f.get("description") or f.get("details") or f.get("detail") or f.get("summary") or ""
    if not str(name).strip() and str(desc).strip():
        name = str(desc).strip()[:80]
    return {
        "name": str(name).strip(),
        "description": str(desc).strip(),
        "priority": str(f.get("priority") or "must").strip().lower(),
    }


def _norm_bom(b) -> dict | None:
    if isinstance(b, str):
        return {"component": b.strip(), "description": "", "category": "", "quantity": 1, "unit_cost": 0}
    if not isinstance(b, dict):
        return None
    comp = (
        b.get("component") or b.get("name") or b.get("part") or b.get("item")
        or b.get("part_name") or b.get("description") or ""
    )
    cost = b.get("unit_cost")
    if cost is None:
        cost = b.get("unit_cost_usd", b.get("cost", b.get("price", b.get("unit_price", 0))))
    if isinstance(cost, str):
        cost = cost.replace("$", "").replace(",", "").strip() or 0
    return {
        "component": str(comp).strip(),
        "description": str(b.get("description") or b.get("spec") or b.get("notes") or "").strip(),
        "category": str(b.get("category") or b.get("type") or "").strip(),
        "quantity": b.get("quantity", b.get("qty", 1)),
        "unit_cost": cost,
        "supplier_hint": str(b.get("supplier_hint") or b.get("supplier") or "").strip(),
    }


def _norm_cost(c) -> dict | None:
    if not isinstance(c, dict):
        return None
    label = c.get("label") or c.get("name") or c.get("item") or c.get("category") or ""
    amount = c.get("amount", c.get("cost", c.get("value", 0)))
    if isinstance(amount, str):
        amount = amount.replace("$", "").replace(",", "").strip() or 0
    return {
        "label": str(label).strip(),
        "category": str(c.get("category") or "other").strip().lower(),
        "basis": str(c.get("basis") or "per_unit").strip().lower(),
        "amount": amount,
        "notes": str(c.get("notes") or c.get("description") or "").strip(),
    }


def _spec_summary_text(data: dict) -> str:
    sections = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(sections, dict):
        return ""
    parts = []
    for key in SECTION_KEYS:
        body = sections.get(key)
        if isinstance(body, str) and body.strip():
            parts.append(f"## {key}\n{body.strip()[:2500]}")
    return "\n\n".join(parts)


def _complete_missing_arrays(provider, product: Product, data: dict, volume: int) -> dict:
    """If features or BOM came back empty, ask the provider once for just those arrays."""
    feats = _pick_list(data, _FEATURE_KEYS)
    bom = _pick_list(data, _BOM_KEYS)
    if feats and bom:
        return data
    fn = getattr(provider, "generate_features_and_bom", None)
    if not callable(fn) or getattr(provider, "name", "") == "mock":
        return data
    try:
        extra = fn(
            product.idea,
            _spec_summary_text(data),
            volume,
            need_features=not feats,
            need_bom=not bom,
        )
    except Exception:
        return data
    if not isinstance(extra, dict):
        return data
    merged = dict(data)
    if not feats:
        extra_feats = _pick_list(extra, _FEATURE_KEYS)
        if extra_feats:
            merged["features"] = extra_feats
    if not bom:
        extra_bom = _pick_list(extra, _BOM_KEYS)
        if extra_bom:
            merged["bom"] = extra_bom
    if not _pick_list(data, _COST_KEYS):
        extra_costs = _pick_list(extra, _COST_KEYS)
        if extra_costs:
            merged["cost_lines"] = extra_costs
    return merged


def _money(value, default="0") -> Decimal:
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _int(value, default: int) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _snapshot_prior_spec(product: Product) -> int:
    """Archive a lightweight snapshot of the current spec before replacing it."""
    if not hasattr(product, "specification"):
        return 0
    old = product.specification
    prior_revision = old.revision
    answers_snapshot = [
        {"question": q.question, "answer": q.answer}
        for q in product.questions.all()
    ]
    SpecRevisionSnapshot.objects.create(
        product=product,
        revision=old.revision,
        generated_at=old.generated_at,
        provider=old.provider,
        model_name=old.model_name,
        bom_total=old.bom_unit_cost,
        amortized_unit_cost=old.amortized_unit_cost,
        answers_snapshot=answers_snapshot,
        validation_status=(old.validation_report or {}).get("status", ""),
    )
    old.delete()
    return prior_revision


def _auto_sync_engineering_bom(product: Product) -> None:
    """Automatically import spec BOM into editable engineering BOM lines if empty."""
    try:
        from engineering.services import seed_bom_from_spec
        if not product.bom_lines.exists():
            seed_bom_from_spec(product, force=False)
    except Exception:
        # Never break spec generation if engineering app isn't ready
        pass


@transaction.atomic
def build_specification(
    product: Product,
    provider_name: str | None = None,
    correction_notes: str | None = None,
    safety_block: str | None = None,
) -> Specification:
    """Call the LLM provider and persist a complete Specification.

    Any existing specification for the product is archived in SpecRevisionSnapshot
    and replaced with an incremented revision number. Injects the universal
    Safety & Misuse-Prevention brief up front, detects product_type (unless
    overridden), runs the Engineering Validator, and seeds the engineering BOM.
    """
    provider = get_provider(provider_name)

    qa_pairs = [
        (q.question, q.answer) for q in product.questions.all()
    ]
    if correction_notes:
        qa_pairs.append((
            "CRITICAL ENGINEERING VALIDATION FIXES REQUIRED FOR THIS REVISION",
            correction_notes,
        ))

    resolved_safety_block = (
        safety_block
        if safety_block is not None
        else build_safety_prompt_block(product, extra_text=correction_notes or "", mode="spec")
    )

    volume_default = 10000
    data = provider.generate_specification(
        product.idea,
        qa_pairs,
        volume_default,
        safety_block=resolved_safety_block,
    )

    prior_revision = _snapshot_prior_spec(product)

    if not isinstance(data, dict):
        data = {}
    volume = _int(data.get("target_unit_volume"), volume_default) or volume_default
    data = _complete_missing_arrays(provider, product, data, volume)
    spec = Specification.objects.create(
        product=product,
        currency=(data.get("currency") or settings.DEFAULT_CURRENCY)[:8],
        target_unit_volume=volume,
        provider=provider.name,
        model_name=provider.model_name,
        generated_at=timezone.now(),
        revision=prior_revision + 1,
    )

    # 1) Narrative sections (8 of the 11 outputs).
    sections = data.get("sections") or {}
    label_lookup = dict(SpecSection.Key.choices)
    for order, key in enumerate(SECTION_KEYS):
        body = sections.get(key) or ""
        if not body.strip():
            body = f"_No content generated for {label_lookup.get(key, key)}._"
        SpecSection.objects.create(
            specification=spec, key=key, order=order, body=body.strip()
        )

    # 2) Features (output #3).
    feat_order = 0
    for f in _pick_list(data, _FEATURE_KEYS):
        f = _norm_feature(f)
        if not f:
            continue
        name = f["name"]
        if not name:
            continue
        order = feat_order
        feat_order += 1
        priority = f.get("priority", "must")
        if priority not in _VALID_PRIORITIES:
            priority = "must"
        Feature.objects.create(
            specification=spec,
            order=order,
            name=name[:160],
            description=(f.get("description") or "").strip(),
            priority=priority,
        )

    # 3) Bill of materials (output #8).
    bom_order = 0
    for b in _pick_list(data, _BOM_KEYS):
        b = _norm_bom(b)
        if not b:
            continue
        component = b["component"]
        if not component:
            continue
        order = bom_order
        bom_order += 1
        BillOfMaterialsItem.objects.create(
            specification=spec,
            order=order,
            component=component[:160],
            description=(b.get("description") or "").strip()[:300],
            category=(b.get("category") or "").strip()[:80],
            quantity=_int(b.get("quantity"), 1) or 1,
            unit_cost=_money(b.get("unit_cost")),
            supplier_hint=(b.get("supplier_hint") or "").strip()[:200],
        )

    # 4) Manufacturing cost breakdown (output #7).
    cost_order = 0
    for c in _pick_list(data, _COST_KEYS):
        c = _norm_cost(c)
        if not c:
            continue
        label = c["label"]
        if not label:
            continue
        order = cost_order
        cost_order += 1
        cat = c.get("category", "other")
        if cat not in _VALID_COST_CATEGORIES:
            cat = "other"
        basis = c.get("basis", "per_unit")
        if basis not in _VALID_BASES:
            basis = "per_unit"
        CostLineItem.objects.create(
            specification=spec,
            order=order,
            label=label[:160],
            category=cat,
            basis=basis,
            amount=_money(c.get("amount")),
            notes=(c.get("notes") or "").strip()[:300],
        )

    # Update product metadata & auto-detect product_type unless manually overridden.
    title = (data.get("title") or "").strip()
    if title and not product.title:
        product.title = title[:200]
    product.status = Product.Status.COMPLETE
    update_fields = ["title", "status", "updated_at"]
    if not product.product_type_override:
        detected = detect_product_type(spec)
        if detected != product.product_type:
            product.product_type = detected
            update_fields.append("product_type")
    product.save(update_fields=update_fields)

    # Run automated engineering validator and persist report.
    validate_specification(spec, save=True)

    # Auto-seed engineering BOM so Sourcing RFQs work immediately.
    _auto_sync_engineering_bom(product)

    return spec


def fix_specification_issues(product: Product, provider_name: str | None = None) -> Specification:
    """Regenerate a new specification revision specifically fixing all validation & safety issues."""
    if not product.has_specification:
        return build_specification(product, provider_name=provider_name)

    spec = product.specification
    report = spec.validation_report or validate_specification(spec)
    issues = [c for c in report.get("checks", []) if c.get("severity") in ("fail", "warning")]

    safety_report = report.get("safety")
    if not safety_report:
        full_text = "\n".join(
            [product.idea or ""]
            + [s.body or "" for s in spec.sections.all()]
            + [f"{b.component} {b.description}" for b in spec.bom_items.all()]
        )
        safety_report = evaluate_spec_safety(product, full_text)

    missing_safeguards = list(safety_report.get("missing_items") or [])
    safety_block = build_safety_prompt_block(
        product,
        mode="fix",
        missing_safeguards=missing_safeguards,
    )

    if not issues and not missing_safeguards:
        notes = "Verify all dimensions, volumes, mechanical callouts, physical safety safeguards, and per-unit BOM math."
    else:
        lines = ["Fix EVERY engineering validation & safety issue below in this new revision:"]
        for idx, iss in enumerate(issues, 1):
            lines.append(
                f"{idx}. [{iss['severity'].upper()}] {iss['title']}: {iss['detail']} "
                f"Required fix: {iss.get('suggestion', '')}"
            )
        notes = "\n".join(lines)

    return build_specification(
        product,
        provider_name=provider_name,
        correction_notes=notes,
        safety_block=safety_block,
    )
