"""Forms for creating and editing photo posts."""

from django import forms
from django.core.files.uploadedfile import UploadedFile

from apps.core.image_utils import ImageValidationError, validate_image_size

from .models import Post
from .services import process_post_image


class PostImageField(forms.ImageField):
    """Reject oversized post images before Pillow decodes them."""

    def to_python(self, data):
        if isinstance(data, UploadedFile):
            try:
                validate_image_size(data)
            except ImageValidationError as exc:
                raise forms.ValidationError(str(exc)) from exc
        return super().to_python(data)


class PostForm(forms.ModelForm):
    """Create a post with a required photo and optional caption."""

    image = PostImageField(
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="JPEG, PNG, or WebP, up to 5 MB. Resized to at most 1600px.",
    )

    class Meta:
        model = Post
        fields = ("caption", "image")
        widgets = {
            "caption": forms.Textarea(
                attrs={"rows": 4, "maxlength": 2200, "placeholder": "Write a caption..."}
            ),
        }

    def clean_caption(self):
        return self.cleaned_data["caption"].strip()

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not isinstance(image, UploadedFile):
            return image
        try:
            return process_post_image(image)
        except ImageValidationError as exc:
            raise forms.ValidationError(str(exc)) from exc


class PostEditForm(PostForm):
    """Edit an existing post; keeping the current photo is allowed."""

    image = PostImageField(
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="Leave empty to keep the current photo. JPEG, PNG, or WebP, up to 5 MB.",
    )

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image is False:
            raise forms.ValidationError("A photo is required for every post.")
        return super().clean_image()
