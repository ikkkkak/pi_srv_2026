import math

from rest_framework import serializers


class CoordinateField(serializers.FloatField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not math.isfinite(value):
            self.fail("invalid")
        return value


class LatitudeField(CoordinateField):
    def __init__(self, **kwargs):
        super().__init__(min_value=-90, max_value=90, **kwargs)


class LongitudeField(CoordinateField):
    def __init__(self, **kwargs):
        super().__init__(min_value=-180, max_value=180, **kwargs)
