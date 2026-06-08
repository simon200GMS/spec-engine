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
    Specification,
    SpecSection,
)
from ..prompts import SECTION_KEYS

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


@transaction.atomic
def build_specification(product: Product, provider_name: str | None = None) -> Specification:
    """Call the LLM provider and persist a complete Specification.

    Any existing specification for the product is replaced (and the revision
    counter bumped) so users can regenerate. Raises LLMError on provider failure
    — the caller is responsible for catching it and surfacing a message.
    """
    provider = get_provider(provider_name)

    qa_pairs = [
        (q.question, q.answer) for q in product.questions.all()
    ]
    volume_default = 10000
    data = provider.generate_specification(product.idea, qa_pairs, volume_default)

    # Preserve revision history across regenerations.
    prior_revision = 0
    if hasattr(product, "specification"):
        prior_revision = product.specification.revision
        product.specification.delete()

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
        category = c.get("category", "other")
        if category not in _VALID_COST_CATEGORIES:
            category = "other"
        basis = c.get("basis", "per_unit")
        if basis not in _VALID_BASES:
            basis = "per_unit"
        CostLineItem.objects.create(
            specification=spec,
            order=order,
            label=label[:160],
            category=category,
            basis=basis,
            amount=_money(c.get("amount")),
            notes=(c.get("notes") or "").strip()[:300],
        )

    # Title fallback: use the generated title if the product has none.
    if not product.title and data.get("title"):
        product.title = str(data["title"])[:200]
    product.status = Product.Status.COMPLETE
    product.save(update_fields=["title", "status", "updated_at"])

    return spec
