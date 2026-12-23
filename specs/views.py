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
from .services import (
    build_specification,
    fix_specification_issues,
    generate_clarifying_questions,
    validate_specification,
)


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
    """Intake page: review the idea and answer clarifying questions.

    Pass ?edit=1 to view and revise saved answers on a completed product and
    generate a new specification revision.
    """
    product = get_object_or_404(Product, pk=pk)
    editing = request.GET.get("edit") == "1"
    if product.status == Product.Status.COMPLETE and product.has_specification and not editing:
        return redirect("specs:spec_detail", pk=product.pk)
    return render(request, "specs/intake.html", {"product": product, "editing": editing})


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
    validation_report = spec.validation_report or validate_specification(spec, save=True)

    context = {
        "product": product,
        "spec": spec,
        "s": section_map,
        "features": spec.features.all(),
        "bom_items": spec.bom_items.all(),
        "cost_lines": spec.cost_lines.all(),
        "per_unit_lines": spec.cost_lines.filter(basis="per_unit"),
        "one_time_lines": spec.cost_lines.filter(basis="one_time"),
        "validation_report": validation_report,
        "revision_history": product.revision_snapshots.all()[:10],
    }
    return render(request, "specs/spec_detail.html", context)


@require_POST
def validate_spec(request, pk):
    """Re-run the automated Engineering Validator on an existing specification."""
    product = get_object_or_404(Product, pk=pk)
    if not product.has_specification:
        messages.info(request, "Generate a specification first.")
        return redirect("specs:product_detail", pk=product.pk)
    report = validate_specification(product.specification, save=True)
    counts = report.get("counts", {})
    messages.info(
        request,
        f"Validation complete: {counts.get('fail', 0)} fail, "
        f"{counts.get('warning', 0)} warning, {counts.get('pass', 0)} pass.",
    )
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)
    return redirect("specs:spec_detail", pk=product.pk)


@require_POST
def fix_spec_issues(request, pk):
    """Generate a new spec revision that resolves flagged validation issues."""
    product = get_object_or_404(Product, pk=pk)
    try:
        spec = fix_specification_issues(product)
        messages.success(request, f"Generated Revision {spec.revision} with AI engineering fixes.")
    except LLMError as exc:
        messages.error(request, f"Could not regenerate fixed spec: {exc}")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)
    return redirect("specs:spec_detail", pk=product.pk)


@require_POST
def set_product_type(request, pk):
    """Override a product's product_type (electronic / mechanical / hybrid)."""
    product = get_object_or_404(Product, pk=pk)
    ptype = request.POST.get("product_type", "").strip()
    valid = {c[0] for c in Product.ProductType.choices}
    if ptype in valid:
        product.product_type = ptype
        product.product_type_override = True
        product.save(update_fields=["product_type", "product_type_override", "updated_at"])
        if product.has_specification:
            validate_specification(product.specification, save=True)
        messages.success(request, f"Product mode set to {product.get_product_type_display()}.")
    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)
    return redirect("engineering:review", pk=product.pk)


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
