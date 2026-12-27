"""Forms for photo story creation and direct story replies."""

from django import forms

from apps.core.image_utils import MAX_IMAGE_BYTES
from apps.stories.services import MAX_STORY_IMAGES


class MultipleFileInput(forms.FileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Clean a list of uploads from an input with the multiple attribute."""

    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_file_clean(item, initial) for item in data]
        return single_file_clean(data, initial)


class StoryCreateForm(forms.Form):
    images = MultipleFileField(
        label="Photos",
        widget=MultipleFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp"}
        ),
        help_text=(
            f"Up to {MAX_STORY_IMAGES} JPEG, PNG, or WebP photos, "
            f"{MAX_IMAGE_BYTES // (1024 * 1024)} MB each. Visible for 24 hours."
        ),
    )
    caption = forms.CharField(
        label="Caption (optional)",
        max_length=300,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Add a caption to your story"}),
    )

    def clean_images(self):
        files = self.cleaned_data.get("images") or []
        if not files:
            raise forms.ValidationError("Choose at least one photo for your story.")
        if len(files) > MAX_STORY_IMAGES:
            raise forms.ValidationError(
                f"A story can contain at most {MAX_STORY_IMAGES} photos."
            )
        for upload in files:
            if upload.size > MAX_IMAGE_BYTES:
                raise forms.ValidationError(
                    f"Each photo must be {MAX_IMAGE_BYTES // (1024 * 1024)} MB or smaller."
                )
        return files


class StoryReplyForm(forms.Form):
    text = forms.CharField(
        label="Reply",
        max_length=500,
        widget=forms.Textarea(
            attrs={"rows": 2, "maxlength": 500, "placeholder": "Send a reply..."}
        ),
    )
