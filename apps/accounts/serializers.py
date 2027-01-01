from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

from .models import User
from .phone import normalize_phone

STAFF_ROLE_CHOICES = [
    (User.Role.AGENT.value, User.Role.AGENT.label),
    (User.Role.LEADER.value, User.Role.LEADER.label),
    (User.Role.OPERATOR.value, User.Role.OPERATOR.label),
    (User.Role.CHIEF.value, User.Role.CHIEF.label),
]


class PhoneField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault("max_length", 30)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        try:
            return normalize_phone(super().to_internal_value(data))
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "phone", "full_name", "role", "language", "created_at"]
        read_only_fields = ["phone", "role", "created_at"]


class UserAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "full_name",
            "role",
            "language",
            "is_active",
            "last_login",
            "created_at",
        ]
        read_only_fields = fields


class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "full_name", "phone", "role"]


class CodeRequestSerializer(serializers.Serializer):
    phone = PhoneField()
    language = serializers.ChoiceField(choices=User.Language.choices, default=User.Language.FRENCH)


class IssuedCodeSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField()


class CodeVerifySerializer(CodeRequestSerializer):
    code = serializers.RegexField(r"^\d{6}$")


class TokenPairSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    user = UserSerializer()


class CodeSessionSerializer(TokenPairSerializer):
    is_new_user = serializers.BooleanField()


class PasswordLoginSerializer(serializers.Serializer):
    phone = PhoneField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = authenticate(
            self.context.get("request"), phone=attrs["phone"], password=attrs["password"]
        )
        if user is None or not user.signs_in_with_password:
            raise AuthenticationFailed("Incorrect phone number or password.")
        attrs["user"] = user
        return attrs


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class StaffSerializer(serializers.ModelSerializer):
    phone = PhoneField()
    role = serializers.ChoiceField(choices=STAFF_ROLE_CHOICES)
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "full_name",
            "role",
            "language",
            "is_active",
            "password",
            "last_login",
            "created_at",
        ]
        read_only_fields = ["last_login", "created_at"]
        extra_kwargs = {"full_name": {"required": True, "allow_blank": False}}

    def validate_phone(self, value):
        others = User.objects.filter(phone=value)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise serializers.ValidationError("This phone number is already in use.")
        return value

    def validate(self, attrs):
        role = attrs.get("role", getattr(self.instance, "role", None))
        password = attrs.get("password")
        needs_password = User(role=role).signs_in_with_password
        has_password = bool(self.instance and self.instance.has_usable_password())
        if needs_password and not password and not has_password:
            raise serializers.ValidationError(
                {"password": ["Team leaders, operators and chiefs need a password."]}
            )
        if password:
            candidate = User(phone=attrs.get("phone", ""), full_name=attrs.get("full_name", ""))
            try:
                validate_password(password, candidate)
            except DjangoValidationError as error:
                raise serializers.ValidationError({"password": error.messages}) from error
        if self.instance and self.instance == self.context["request"].user:
            if role != self.instance.role or attrs.get("is_active") is False:
                raise serializers.ValidationError(
                    "You cannot change your own role or disable your own account."
                )
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        return User.objects.create_user(password=password, **validated_data)

    @transaction.atomic
    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        if password:
            instance.set_password(password)
        previous_role = instance.role
        user = super().update(instance, validated_data)
        if user.role != previous_role:
            self.leave_teams(user, previous_role)
        return user

    def leave_teams(self, user, previous_role):
        from apps.operations.models import Team

        if previous_role == User.Role.AGENT:
            user.teams.clear()
        elif previous_role == User.Role.LEADER:
            Team.objects.filter(leader=user).update(leader=None)
