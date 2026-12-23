"""Views implementing the Phase 1 workflow.

Workflow:
    home  ->  create product (enter idea)
          ->  intake (answer AI-generated clarifying questions)
          ->  generate (call provider, build spec)  [synchronous]
          ->  spec_detail (professional document, printable)
"""

from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import can_delete_product

from .forms import ProductIdeaForm
from .llm import LLMError
from .models import Product
from .services import build_specification, generate_clarifying_questions


def home(request):
    if request.method == "POST":
        form = ProductIdeaForm(request.POST)
        if form.is_valid():
            product = form.save(commit=False)
            if request.user.is_authenticated:
                product.owner = request.user
            product.save()
            try:
                generate_clarifying_questions(product)
            except LLMError as exc:
                messages.error(request, f"Could not start intake: {exc}")
                product.status = Product.Status.FAILED
                product.save(update_fields=["status"])
            return redirect("specs:product_detail", pk=product.pk)
    else:
        form = ProductIdeaForm()

    products = Product.objects.all()[:25]
    return render(request, "specs/home.html", {"form": form, "products": products})


def product_detail(request, pk):
    """Intake page: review the idea and answer clarifying questions."""
    product = get_object_or_404(Product, pk=pk)
    if product.status == Product.Status.COMPLETE and product.has_specification:
        return redirect("specs:spec_detail", pk=product.pk)
    return render(request, "specs/intake.html", {"product": product})


@require_POST
def save_answers(request, pk):
    """Persist clarifying-question answers (HTMX). Returns the progress partial."""
    product = get_object_or_404(Product, pk=pk)
    for question in product.questions.all():
        answer = request.POST.get(f"q_{question.id}", "").strip()
        if answer != question.answer:
            question.answer = answer
            question.save()

    if product.all_questions_answered and product.status == Product.Status.INTAKE:
        product.status = Product.Status.READY
        product.save(update_fields=["status", "updated_at"])
    elif not product.all_questions_answered and product.status == Product.Status.READY:
        product.status = Product.Status.INTAKE
        product.save(update_fields=["status", "updated_at"])

    return render(request, "specs/partials/intake_status.html", {"product": product})


@require_POST
def regenerate_questions(request, pk):
    product = get_object_or_404(Product, pk=pk)
    try:
        generate_clarifying_questions(product)
        messages.success(request, "Generated a fresh set of clarifying questions.")
    except LLMError as exc:
        messages.error(request, f"Could not regenerate questions: {exc}")
    return redirect("specs:product_detail", pk=product.pk)


@require_POST
def generate(request, pk):
    """Run synchronous specification generation, then go to the document."""
    product = get_object_or_404(Product, pk=pk)

    # Capture any last-second answers submitted with the generate request.
    for question in product.questions.all():
        answer = request.POST.get(f"q_{question.id}")
        if answer is not None and answer.strip() != question.answer:
            question.answer = answer.strip()
            question.save()

    try:
        build_specification(product)
    except LLMError as exc:
        product.status = Product.Status.FAILED
        product.save(update_fields=["status", "updated_at"])
        messages.error(request, f"Generation failed: {exc}")
        return redirect("specs:product_detail", pk=product.pk)

    messages.success(request, "Specification generated.")
    return redirect("specs:spec_detail", pk=product.pk)


def spec_detail(request, pk):
    """The generated specification document (professional, printable)."""
    product = get_object_or_404(Product, pk=pk)
    if not product.has_specification:
        messages.info(request, "This product has no specification yet.")
        return redirect("specs:product_detail", pk=product.pk)

    spec = product.specification
    section_map = {s.key: s for s in spec.sections.all()}

    context = {
        "product": product,
        "spec": spec,
        "s": section_map,
        "features": spec.features.all(),
        "bom_items": spec.bom_items.all(),
        "cost_lines": spec.cost_lines.all(),
        "per_unit_lines": spec.cost_lines.filter(basis="per_unit"),
        "one_time_lines": spec.cost_lines.filter(basis="one_time"),
    }
    return render(request, "specs/spec_detail.html", context)


@require_POST
def delete_product(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if not can_delete_product(request.user, product):
        raise PermissionDenied("You don't have permission to delete this project.")
    if request.POST.get("confirm", "").strip() != "DELETE":
        messages.error(request, "Deletion not confirmed — nothing was deleted.")
        return redirect(request.META.get("HTTP_REFERER") or "root")
    name = product.title or "Project"
    product.delete()
    messages.success(request, f"“{name}” and all its data were permanently deleted.")
    return redirect("root")
