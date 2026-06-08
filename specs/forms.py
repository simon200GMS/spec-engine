from django import forms

from .models import Product


class ProductIdeaForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["title", "idea"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "Optional working name (we can generate one for you)",
                    "class": "field",
                }
            ),
            "idea": forms.Textarea(
                attrs={
                    "placeholder": (
                        "Describe your product idea in plain language.\n\n"
                        "Example: I want a handheld educational math game for "
                        "children age 6-10."
                    ),
                    "rows": 6,
                    "class": "field",
                    "autofocus": "autofocus",
                }
            ),
        }
        labels = {"title": "Product name", "idea": "Your product idea"}

    def clean_idea(self):
        idea = self.cleaned_data["idea"].strip()
        if len(idea) < 15:
            raise forms.ValidationError(
                "Please describe your idea in a little more detail (at least a sentence)."
            )
        return idea
