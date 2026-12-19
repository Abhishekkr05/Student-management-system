import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
DEVELOPMENT = os.getenv("SMS_DEVELOPMENT") == "1"
DEBUG = DEVELOPMENT
REQUIRE_ADMIN_MFA = not DEVELOPMENT or os.getenv("SMS_REQUIRE_ADMIN_MFA") == "1"
SECRET_KEY = os.getenv("SMS_SECRET_KEY")
if not SECRET_KEY:
    if not DEVELOPMENT:
        raise ImproperlyConfigured("Set SMS_SECRET_KEY.")
    SECRET_KEY = "django-insecure-local-development-only"

ALLOWED_HOSTS = os.getenv("SMS_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
CSRF_TRUSTED_ORIGINS = os.getenv("SMS_TRUSTED_ORIGINS", "").split()
SESSION_COOKIE_SECURE = not DEVELOPMENT
CSRF_COOKIE_SECURE = not DEVELOPMENT
PUBLIC_ORIGIN = os.getenv("SMS_PUBLIC_ORIGIN", "").rstrip("/")
SECURE_REFERRER_POLICY = "same-origin"
if os.getenv("SMS_TRUST_HTTPS_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_AGE = 8 * 60 * 60

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "sms",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "sms.security.AdminMFAMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "sms.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "OPTIONS": {"transaction_mode": "IMMEDIATE"},
    "NAME": os.getenv("SMS_DATABASE", BASE_DIR / "db.sqlite3"),
}}
if postgres_host := os.getenv("SMS_POSTGRES_HOST"):
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": postgres_host,
        "PORT": os.getenv("SMS_POSTGRES_PORT", "5432"),
        "NAME": os.environ["SMS_POSTGRES_DB"],
        "USER": os.environ["SMS_POSTGRES_USER"],
        "PASSWORD": os.environ["SMS_POSTGRES_PASSWORD"],
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "sms.User"
AUTHENTICATION_BACKENDS = ["sms.identity.ContactBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"
LANGUAGE_CODE = "en-in"
LANGUAGES = [("en-in", "English"), ("hi", "हिन्दी")]
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True

PASSWORD_RESET_TIMEOUT = 15 * 60
OTP_TOTP_ISSUER = "School Management System"
EMAIL_HOST = os.getenv("SMS_SMTP_HOST", "localhost")
EMAIL_PORT = int(os.getenv("SMS_SMTP_PORT", "587"))
EMAIL_HOST_USER = os.getenv("SMS_SMTP_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("SMS_SMTP_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("SMS_SMTP_TLS", "1") == "1"
EMAIL_TIMEOUT = 5
DEFAULT_FROM_EMAIL = os.getenv("SMS_FROM_EMAIL", "school-portal@example.test")
if DEVELOPMENT and os.getenv("SMS_RECOVERY_CONSOLE") == "1":
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
TWILIO_ACCOUNT_SID = os.getenv("SMS_TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("SMS_TWILIO_AUTH_TOKEN", "")
TWILIO_SENDER = os.getenv("SMS_TWILIO_SENDER", "")
