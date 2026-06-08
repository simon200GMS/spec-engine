from django import forms
from django.contrib.auth import get_user_model

from .models import (
    Component,
    DesignDecision,
    Discussion,
    EngineeringTask,
    ProjectAssignment,
    ProjectFile,
    SpecReview,
    Supplier,
    TaskAttachment,
)

User = get_user_model()


def _engineers():
    return User.objects.filter(
        is_active=True,
        profile__role__in=["engineer", "manager", "admin"],
    ).order_by("username")


class _Styled(forms.ModelForm):
    """Apply the shared .field CSS class to all visible widgets."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, (forms.CheckboxInput,)):
                continue
            css = w.attrs.get("class", "")
            w.attrs["class"] = (css + " field").strip()


class TaskForm(_Styled):
    class Meta:
        model = EngineeringTask
        fields = ["kind", "title", "status", "priority", "assignee", "due_date", "notes"]
        widgets = {
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignee"].queryset = _engineers()
        self.fields["assignee"].required = False


class TaskAttachmentForm(forms.ModelForm):
    class Meta:
        model = TaskAttachment
        fields = ["file", "label"]


class ProjectFileForm(_Styled):
    class Meta:
        model = ProjectFile
        fields = ["kind", "file", "title", "description"]


class ReviewForm(_Styled):
    class Meta:
        model = SpecReview
        fields = ["status", "summary"]
        widgets = {"summary": forms.Textarea(attrs={"rows": 3})}


class DiscussionForm(_Styled):
    class Meta:
        model = Discussion
        fields = ["source", "body", "internal_only"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}


class DecisionForm(_Styled):
    class Meta:
        model = DesignDecision
        fields = ["category", "title", "original_value", "new_value", "reason"]
        widgets = {"reason": forms.Textarea(attrs={"rows": 2})}


class ComponentChangeForm(forms.Form):
    """Select/replace the component for one hardware category on a project."""

    component = forms.ModelChoiceField(
        queryset=Component.objects.none(), required=False,
        help_text="Pick from the catalog, or leave blank and type a custom name.",
    )
    name_override = forms.CharField(max_length=160, required=False, label="Custom name")
    quantity = forms.IntegerField(min_value=1, initial=1)
    unit_cost_override = forms.DecimalField(
        max_digits=10, decimal_places=2, required=False, label="Unit cost override"
    )
    supplier = forms.ModelChoiceField(queryset=Supplier.objects.all(), required=False)
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}), required=False,
        help_text="Logged in the design-decision history.",
    )

    def __init__(self, *args, category=None, **kwargs):
        super().__init__(*args, **kwargs)
        if category:
            self.fields["component"].queryset = Component.objects.filter(
                category=category, is_active=True
            )
        for name, field in self.fields.items():
            if name != "supplier" or True:
                css = field.widget.attrs.get("class", "")
                field.widget.attrs["class"] = (css + " field").strip()


class AssignmentForm(_Styled):
    class Meta:
        model = ProjectAssignment
        fields = ["engineer", "role"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["engineer"].queryset = _engineers()
