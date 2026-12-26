"""Registration and profile editing forms."""

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.files.uploadedfile import UploadedFile

from .models import Profile, User
from .services import (
    MAX_AVATAR_BYTES,
    AvatarValidationError,
    process_avatar,
)


class AvatarField(forms.ImageField):
    """Reject oversized uploads before Pillow decodes them."""

    def to_python(self, data):
        if isinstance(data, UploadedFile) and data.size > MAX_AVATAR_BYTES:
            raise forms.ValidationError("Image is too large. Maximum size is 5 MB.")
        return super().to_python(data)


class RegistrationForm(UserCreationForm):
    """Register a new account with a unique username and email."""

    email = forms.EmailField(
        required=True,
        max_length=254,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@example.com"}
        ),
    )

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"].lower()
        if commit:
            user.save()
        return user


class ProfileEditForm(forms.ModelForm):
    """Edit only the authenticated user's own public profile fields."""

    avatar = AvatarField(
        required=False,
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/jpeg,image/png,image/webp"}
        ),
    )

    class Meta:
        model = Profile
        fields = ("display_name", "bio", "avatar", "website", "location")
        widgets = {
            "display_name": forms.TextInput(attrs={"maxlength": 80}),
            "bio": forms.Textarea(attrs={"rows": 4, "maxlength": 300}),
            "website": forms.URLInput(attrs={"placeholder": "https://example.com"}),
            "location": forms.TextInput(attrs={"maxlength": 100}),
        }

    def clean_bio(self):
        return self.cleaned_data["bio"].strip()

    def clean_display_name(self):
        return self.cleaned_data["display_name"].strip()

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if not isinstance(avatar, UploadedFile):
            return avatar
        try:
            return process_avatar(avatar)
        except AvatarValidationError as exc:
            raise forms.ValidationError(str(exc)) from exc
