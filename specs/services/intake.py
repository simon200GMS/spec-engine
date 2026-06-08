"""Intake step: turn a raw idea into a short set of clarifying questions."""

from __future__ import annotations

from django.db import transaction

from ..llm import get_provider
from ..models import ClarifyingQuestion, Product


@transaction.atomic
def generate_clarifying_questions(product: Product, provider_name: str | None = None):
    """Generate and persist clarifying questions for a product.

    Replaces any existing (unanswered) question set and moves the product into
    the INTAKE state. Returns the created questions.
    """
    provider = get_provider(provider_name)
    questions = provider.generate_questions(product.idea)

    product.questions.all().delete()
    created = [
        ClarifyingQuestion.objects.create(
            product=product,
            order=i,
            question=q["question"],
            helptext=q.get("helptext", ""),
        )
        for i, q in enumerate(questions)
    ]

    product.status = Product.Status.INTAKE
    product.save(update_fields=["status", "updated_at"])
    return created
