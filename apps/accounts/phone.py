import phonenumbers
from django.conf import settings
from django.core.exceptions import ValidationError


def normalize_phone(value):
    try:
        number = phonenumbers.parse(str(value), settings.PHONE_DEFAULT_REGION)
    except phonenumbers.NumberParseException as error:
        raise ValidationError("Enter a valid phone number.") from error
    if not phonenumbers.is_valid_number(number):
        raise ValidationError("Enter a valid phone number.")
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
