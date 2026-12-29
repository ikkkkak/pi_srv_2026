from .base import *
from .base import env

DEBUG = True
SECRET_KEY = env("SECRET_KEY", default="local-development-key-change-me-before-deploying")
ALLOWED_HOSTS = ["*"]
CORS_ALLOW_ALL_ORIGINS = True
