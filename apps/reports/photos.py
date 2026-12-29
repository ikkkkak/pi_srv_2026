from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from rest_framework import serializers

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class PhotoField(serializers.ImageField):
    def to_internal_value(self, data):
        if getattr(data, "size", 0) > settings.REPORT_PHOTO_MAX_BYTES:
            limit = settings.REPORT_PHOTO_MAX_BYTES // (1024 * 1024)
            raise serializers.ValidationError(f"Each photo must be {limit} MB or smaller.")
        upload = super().to_internal_value(data)
        if upload.image.format not in ALLOWED_FORMATS:
            raise serializers.ValidationError("Use a JPEG, PNG or WebP photo.")
        width, height = upload.image.size
        if width * height > settings.REPORT_PHOTO_MAX_PIXELS:
            raise serializers.ValidationError("This photo has too many pixels.")
        return self.clean_photo(upload)

    def clean_photo(self, upload):
        upload.seek(0)
        try:
            with Image.open(upload) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, ValueError) as error:
            raise serializers.ValidationError("This photo could not be read.") from error
        side = settings.REPORT_PHOTO_MAX_SIDE
        image.thumbnail((side, side))
        clean = Image.new("RGB", image.size)
        clean.paste(image)
        output = BytesIO()
        clean.save(output, format="JPEG", quality=85, optimize=True)
        return ContentFile(output.getvalue(), name="photo.jpg")
