"""Forms for creating and editing photo posts and reel videos."""

from django import forms
from django.core.files.uploadedfile import UploadedFile

from apps.core.image_utils import ImageValidationError, validate_image_size
from apps.core.video_utils import (
    MAX_VIDEO_BYTES,
    VideoValidationError,
    validate_video_upload,
)

from .models import Post
from .services import process_post_image

CAPTION_WIDGET = forms.Textarea(
    attrs={"rows": 4, "maxlength": 2200, "placeholder": "Write a caption..."}
)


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
        return self.cleaned_data.get("caption", "").strip()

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


class ReelForm(forms.ModelForm):
    """Upload a reel video with an optional caption."""

    video = forms.FileField(
        label="Reel video",
        widget=forms.ClearableFileInput(
            attrs={
                "accept": "video/mp4,video/webm",
                "data-reel-file": "",
            }
        ),
        help_text=(
            f"MP4 or WebM, up to {MAX_VIDEO_BYTES // (1024 * 1024)} MB. "
            "Videos are stored as uploaded."
        ),
    )

    class Meta:
        model = Post
        fields = ("caption", "video")
        widgets = {"caption": CAPTION_WIDGET}

    def clean_caption(self):
        return self.cleaned_data.get("caption", "").strip()

    def clean_video(self):
        video = self.cleaned_data.get("video")
        if not video:
            raise forms.ValidationError("A video file is required.")
        try:
            validate_video_upload(video)
        except VideoValidationError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return video


class ReelEditForm(forms.ModelForm):
    """Edit a reel caption while keeping its uploaded video."""

    class Meta:
        model = Post
        fields = ("caption",)
        widgets = {"caption": CAPTION_WIDGET}

    def clean_caption(self):
        return self.cleaned_data.get("caption", "").strip()
