"""Forms for reporting users and posts."""

from django import forms

from .models import ContentReport


class ContentReportForm(forms.ModelForm):
    """Reason and optional details for an abuse report."""

    class Meta:
        model = ContentReport
        fields = ("reason", "details")
        widgets = {
            "details": forms.Textarea(
                attrs={
                    "rows": 4,
                    "maxlength": 1000,
                    "placeholder": "Tell moderators what happened (optional)...",
                }
            ),
        }

    def clean_details(self):
        return (self.cleaned_data.get("details") or "").strip()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("reason") == ContentReport.Reason.OTHER and not cleaned.get("details"):
            self.add_error(
                "details", "Please describe the issue when choosing 'Something else'."
            )
        return cleaned
