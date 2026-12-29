from rest_framework import serializers

from apps.reports.models import Category


class PeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, attrs):
        start, end = attrs.get("date_from"), attrs.get("date_to")
        if start and end and start > end:
            raise serializers.ValidationError("date_from must be before date_to.")
        return attrs


class HotspotQuerySerializer(PeriodSerializer):
    cell = serializers.IntegerField(
        min_value=100, max_value=10000, default=500, help_text="Cell size in metres"
    )
    minimum = serializers.IntegerField(
        min_value=1, max_value=100, default=2, help_text="Minimum number of reports"
    )
    category = serializers.SlugRelatedField(
        slug_field="code", queryset=Category.objects.all(), required=False
    )


class CategoryCountSerializer(serializers.Serializer):
    code = serializers.CharField()
    name_fr = serializers.CharField()
    name_ar = serializers.CharField()
    name_en = serializers.CharField()
    total = serializers.IntegerField()
    open = serializers.IntegerField()


class OverviewSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    open = serializers.IntegerField()
    overdue = serializers.IntegerField()
    escalated = serializers.IntegerField()
    duplicates = serializers.IntegerField()
    confirmations = serializers.IntegerField()
    average_resolution_hours = serializers.FloatField(allow_null=True)
    on_time_rate = serializers.FloatField(allow_null=True, help_text="Percentage from 0 to 100")
    by_status = serializers.DictField(child=serializers.IntegerField())
    by_priority = serializers.DictField(child=serializers.IntegerField())
    by_category = CategoryCountSerializer(many=True)


class TrendSerializer(serializers.Serializer):
    date = serializers.DateField()
    created = serializers.IntegerField()
    resolved = serializers.IntegerField()


class HotspotSerializer(serializers.Serializer):
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    reports = serializers.IntegerField()
    average_priority = serializers.FloatField()
