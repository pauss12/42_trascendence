from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    email = models.EmailField(unique=True)
    # Google account ID ("sub") when the user signs in with Google.
    google_sub = models.CharField(max_length=255, unique=True, null=True, blank=True)
    # Two-step verification (TOTP). Empty secret = turned off.
    totp_secret = models.CharField(max_length=64, blank=True, default="")
    # Last time step used, so the same code cannot be used twice.
    totp_last_step = models.BigIntegerField(null=True, blank=True)
    # SHA-256 hashes of the unused recovery codes.
    recovery_codes = models.JSONField(default=list, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_lower_email")]

    @property
    def two_factor_enabled(self):
        return bool(self.totp_secret)

    def __str__(self):
        return self.email
