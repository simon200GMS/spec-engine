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

    volume = _int(data.get("target_unit_volume"), volume_default) or volume_default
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
    for order, f in enumerate(data.get("features") or []):
        name = (f.get("name") or "").strip()
        if not name:
            continue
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
    for order, b in enumerate(data.get("bom") or []):
        component = (b.get("component") or "").strip()
        if not component:
            continue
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
    for order, c in enumerate(data.get("cost_lines") or []):
        label = (c.get("label") or "").strip()
        if not label:
            continue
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
