from django.contrib.auth.base_user import BaseUserManager
from django.core.exceptions import ValidationError

from .phone import normalize_phone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def get_by_natural_key(self, phone):
        try:
            return self.get(phone=normalize_phone(phone))
        except ValidationError as error:
            raise self.model.DoesNotExist from error

    def create_user(self, phone, password=None, **fields):
        user = self.model(phone=normalize_phone(phone), **fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **fields):
        fields["role"] = self.model.Role.CHIEF
        fields["is_staff"] = True
        fields["is_superuser"] = True
        return self.create_user(phone, password, **fields)
