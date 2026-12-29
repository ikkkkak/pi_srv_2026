from rest_framework import serializers

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    reference = serializers.CharField(source="report.reference", read_only=True)

    class Meta:
        model = Notification
        fields = ["id", "kind", "message", "report", "reference", "read_at", "created_at"]
        read_only_fields = fields


class UnreadCountSerializer(serializers.Serializer):
    unread = serializers.IntegerField()
