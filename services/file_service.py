"""
Safe image upload validation and storage using Pillow and UUID filenames.
Never trusts client-supplied filenames or MIME headers alone.
"""
import os
import uuid
from io import BytesIO
from pathlib import Path
from PIL import Image, UnidentifiedImageError


def save_complaint_photo(
    file_storage,
    upload_folder: str,
    allowed_extensions: set[str],
    max_bytes: int,
) -> tuple[str | None, str | None]:
    """
    Validate and save an uploaded image.
    Returns (saved_filename, error_message).
    """
    if not file_storage or not file_storage.filename:
        return None, None

    original_name = file_storage.filename.strip()
    if "." not in original_name:
        return None, "Uploaded file must have a valid image extension."

    ext = original_name.rsplit(".", 1)[1].lower()
    if ext not in allowed_extensions:
        return (
            None,
            f"Unsupported image format '.{ext}'. Allowed: {', '.join(sorted(allowed_extensions))}.",
        )

    raw_bytes = file_storage.read(max_bytes + 1)
    if len(raw_bytes) == 0:
        return None, "Uploaded image file is empty."
    if len(raw_bytes) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        return None, f"Image exceeds maximum size of {limit_mb} MB."

    # Verify the bytes actually represent a valid image using Pillow
    try:
        img = Image.open(BytesIO(raw_bytes))
        img.verify()
        actual_format = (img.format or "").lower()
    except (UnidentifiedImageError, OSError, SyntaxError):
        return None, "Uploaded file is not a valid or readable image."

    format_ext_map = {
        "jpeg": "jpg",
        "jpg": "jpg",
        "png": "png",
        "webp": "webp",
    }
    safe_ext = format_ext_map.get(actual_format)
    if not safe_ext:
        return None, "Image content must be PNG, JPEG, or WEBP."

    Path(upload_folder).mkdir(parents=True, exist_ok=True)
    unique_filename = f"{uuid.uuid4().hex}.{safe_ext}"
    destination = os.path.join(upload_folder, unique_filename)

    with open(destination, "wb") as out_file:
        out_file.write(raw_bytes)

    return unique_filename, None
