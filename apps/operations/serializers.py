from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from apps.accounts.models import User
from apps.accounts.serializers import PersonSerializer

from .models import Assignment, Team


class TeamSerializer(serializers.ModelSerializer):
    leader = PersonSerializer(read_only=True)
    leader_id = serializers.PrimaryKeyRelatedField(
        source="leader",
        queryset=User.objects.filter(role=User.Role.LEADER, is_active=True),
        write_only=True,
        required=False,
        allow_null=True,
        validators=[
            UniqueValidator(
                queryset=Team.objects.all(), message="This person already leads another team."
            )
        ],
    )
    members = PersonSerializer(many=True, read_only=True)
    member_ids = serializers.PrimaryKeyRelatedField(
        source="members",
        queryset=User.objects.filter(role=User.Role.AGENT, is_active=True),
        many=True,
        write_only=True,
        required=False,
    )
    active_reports = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Team
        fields = [
            "id",
            "name",
            "leader",
            "leader_id",
            "members",
            "member_ids",
            "is_active",
            "active_reports",
        ]


class AssignmentSerializer(serializers.ModelSerializer):
    team_name = serializers.CharField(source="team.name", read_only=True)
    assignee = PersonSerializer(
        read_only=True,
        allow_null=True,
        help_text="Set when the report is assigned to the team leader personally.",
    )

    class Meta:
        model = Assignment
        fields = ["id", "team", "team_name", "assignee", "instructions", "created_at"]
        read_only_fields = fields
