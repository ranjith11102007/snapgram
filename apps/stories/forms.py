"""Forms for photo/video story creation and direct story replies."""

import json

from django import forms

from apps.core.image_utils import MAX_IMAGE_BYTES
from apps.core.video_utils import (
    MAX_STORY_CLIP_MS,
    MAX_VIDEO_BYTES,
    VideoValidationError,
    is_video_upload,
    validate_video_upload,
)
from apps.stories.services import (
    MAX_STORY_IMAGES,
    MIN_STORY_CLIP_MS,
    normalize_story_edits,
    resolve_mention_users,
)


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
    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    images = MultipleFileField(
        label="Photos & videos",
        widget=MultipleFileInput(
            attrs={
                "accept": (
                    "image/jpeg,image/png,image/webp,"
                    "video/mp4,video/webm"
                ),
                "data-story-files": "",
            }
        ),
        help_text=(
            f"Up to {MAX_STORY_IMAGES} photos or videos. JPEG, PNG, or WebP "
            f"photos up to {MAX_IMAGE_BYTES // (1024 * 1024)} MB; MP4 or WebM "
            f"videos up to {MAX_VIDEO_BYTES // (1024 * 1024)} MB. Visible for "
            "24 hours."
        ),
    )
    caption = forms.CharField(
        label="Caption (optional)",
        max_length=300,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Add a caption to your story"}),
    )
    mentions = forms.CharField(
        label="Mention people (optional)",
        max_length=300,
        required=False,
        widget=forms.TextInput(
            attrs={
                "placeholder": "@alice @bob",
                "autocomplete": "off",
                "data-mentions-input": "",
            }
        ),
        help_text=(
            "Tag people who should see this story. Separate usernames with "
            "spaces or commas; each person gets a notification."
        ),
    )
    edits = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={"data-story-edits": ""}),
    )

    def clean_mentions(self):
        raw = (self.cleaned_data.get("mentions") or "").strip()
        if not raw:
            return []
        if self.user is None:
            return raw
        try:
            resolved = resolve_mention_users(raw, self.user)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        return [user.username for user in resolved]

    def clean_images(self):
        files = self.cleaned_data.get("images") or []
        if not files:
            raise forms.ValidationError(
                "Choose at least one photo or video for your story."
            )
        if len(files) > MAX_STORY_IMAGES:
            raise forms.ValidationError(
                f"A story can contain at most {MAX_STORY_IMAGES} photos or videos."
            )
        for upload in files:
            if is_video_upload(upload):
                try:
                    validate_video_upload(upload)
                except VideoValidationError as exc:
                    raise forms.ValidationError(str(exc)) from exc
            elif upload.size > MAX_IMAGE_BYTES:
                raise forms.ValidationError(
                    f"Each photo must be {MAX_IMAGE_BYTES // (1024 * 1024)} MB or smaller."
                )
        return files

    def clean_edits(self):
        """Parse the optional client-side editor JSON.

        Returns a list aligned with the uploaded files, or [] when absent.
        """
        raw = (self.cleaned_data.get("edits") or "").strip()
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise forms.ValidationError("Could not read the story edits.") from exc
        if not isinstance(parsed, list):
            raise forms.ValidationError("Could not read the story edits.")
        files = self.cleaned_data.get("images") or []
        if files and len(parsed) != len(files):
            raise forms.ValidationError(
                "The story edits did not match the selected files. Reload and try again."
            )
        try:
            return normalize_story_edits(parsed, len(files))
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc

    def clean(self):
        cleaned = super().clean()
        files = cleaned.get("images") or []
        edits = cleaned.get("edits") or []
        if files and edits:
            for upload, edit in zip(files, edits):
                if not is_video_upload(upload):
                    continue
                start = edit.get("trim_start_ms", 0)
                end = edit.get("trim_end_ms", 0)
                if end == 0:
                    continue
                if end - start < MIN_STORY_CLIP_MS:
                    self.add_error(
                        "edits",
                        "Each trimmed video clip must be at least 1 second long.",
                    )
                    break
                if end > MAX_STORY_CLIP_MS:
                    self.add_error(
                        "edits",
                        "Video clips can be at most 60 seconds long.",
                    )
                    break
        return cleaned


class StoryReplyForm(forms.Form):
    text = forms.CharField(
        label="Reply",
        max_length=500,
        widget=forms.Textarea(
            attrs={"rows": 2, "maxlength": 500, "placeholder": "Send a reply..."}
        ),
    )
