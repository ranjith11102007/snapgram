"""Profile avatar validation, processing, and file lifecycle helpers."""

from uuid import uuid4

from apps.core.image_utils import (
    ALLOWED_IMAGE_FORMATS,
    MAX_IMAGE_BYTES,
    MAX_IMAGE_DIMENSION,
    ImageValidationError,
    delete_image_file,
    process_image,
)

MAX_AVATAR_BYTES = MAX_IMAGE_BYTES
AVATAR_SIZE = (512, 512)
AvatarValidationError = ImageValidationError


def avatar_upload_path(instance, filename):
    """Generate an unpredictable extension-matching path, ignoring the client filename."""
    del instance, filename
    return f"avatars/{uuid4().hex}.webp"


def process_avatar(uploaded_file):
    """Validate and center-crop an avatar to a 512x512 WebP ContentFile."""
    if not uploaded_file:
        return None
    return process_image(uploaded_file, square_size=AVATAR_SIZE)


def delete_avatar_file(avatar_field):
    """Safely remove a stored avatar file."""
    delete_image_file(avatar_field)
