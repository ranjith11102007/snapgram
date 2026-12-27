"""Registration and profile editing forms."""

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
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


class SnapgramAuthenticationForm(AuthenticationForm):
    """Sign in with either an account's username or its email address."""

    username = forms.CharField(
        label="Email or username",
        max_length=254,
        widget=forms.TextInput(
            attrs={
                "autofocus": True,
                "autocapitalize": "none",
                "autocomplete": "username",
                "class": "auth-input",
                "placeholder": "Email or username",
                "spellcheck": "false",
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "class": "auth-input",
                "placeholder": "Password",
            }
        ),
    )
    remember_me = forms.BooleanField(
        label="Remember me",
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={"class": "auth-checkbox-input"}),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": (
            "Please enter a correct email or username and password. "
            "Note that both fields may be case-sensitive."
        ),
    }

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        # Email identifiers can be longer than the username model field.
        self.fields["username"].max_length = 254
        self.fields["username"].widget.attrs["maxlength"] = 254

    def clean(self):
        """Keep Django's auth checks while adding a case-insensitive email path."""
        identifier = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")

        if identifier is not None and password:
            identifier = identifier.strip()
            self.user_cache = authenticate(
                self.request, username=identifier, password=password
            )
            if self.user_cache is None:
                UserModel = get_user_model()
                email_match = (
                    UserModel.objects.filter(email__iexact=identifier)
                    .only(UserModel.USERNAME_FIELD)
                    .first()
                )
                if email_match is not None:
                    self.user_cache = authenticate(
                        self.request,
                        username=email_match.get_username(),
                        password=password,
                    )
            if self.user_cache is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)

        return self.cleaned_data


class RegistrationForm(UserCreationForm):
    """Register a new account with a display name, username, and email."""

    full_name = forms.CharField(
        label="Full Name",
        max_length=80,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "name",
                "class": "auth-input",
                "placeholder": "Your full name",
            }
        ),
    )
    email = forms.EmailField(
        label="Email Address",
        required=True,
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "class": "auth-input",
                "placeholder": "you@example.com",
            }
        ),
    )

    class Meta:
        model = User
        fields = ("full_name", "username", "email", "password1", "password2")
        labels = {
            "username": "Username",
            "password1": "Password",
            "password2": "Confirm Password",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "autocomplete": "username",
                "autocapitalize": "none",
                "class": "auth-input",
                "placeholder": "Choose a username",
                "spellcheck": "false",
            }
        )
        self.fields["username"].help_text = (
            "Letters, digits and @/./+/-/_ only."
        )
        self.fields["password1"].label = "Password"
        self.fields["password1"].widget.attrs.update(
            {
                "autocomplete": "new-password",
                "class": "auth-input",
                "placeholder": "Create a password",
            }
        )
        self.fields["password1"].help_text = (
            "Use at least 8 characters and avoid common or personal passwords."
        )
        self.fields["password2"].label = "Confirm Password"
        self.fields["password2"].widget.attrs.update(
            {
                "autocomplete": "new-password",
                "class": "auth-input",
                "placeholder": "Repeat your password",
            }
        )
        self.fields["password2"].help_text = ""
        self.fields["full_name"].widget.attrs["maxlength"] = 80
        self.fields["full_name"].widget.attrs["autofocus"] = True
        self.fields["username"].widget.attrs.pop("autofocus", None)

    def clean_full_name(self):
        return " ".join(self.cleaned_data["full_name"].split())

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
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.display_name = self.cleaned_data["full_name"]
            profile.save(update_fields=["display_name", "updated_at"])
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
