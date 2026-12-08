from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models

# Role groups. The superuser creates the users and adds them to these groups in the admin site.
REVIEW_GROUP = "Reviewers"
RECRUITER_GROUP = "Recruiters"
BOARD_GROUP = "Board"
LEGACY_REVIEW_GROUP = "Review Committee"  # old name, renamed to "Reviewers" by the setup command
ROLE_GROUPS = (REVIEW_GROUP, RECRUITER_GROUP, BOARD_GROUP)


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        if extra.get("is_staff") is not True or extra.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_staff=True and is_superuser=True.")
        return self._create_user(email, password, **extra)


class User(AbstractUser):
    """Members sign in with their email address."""

    username = None
    email = models.EmailField("email address", unique=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    objects = UserManager()

    def _group_names(self):
        if not hasattr(self, "_group_names_cache"):
            self._group_names_cache = {name.lower() for name in self.groups.values_list("name", flat=True)}
        return self._group_names_cache

    def _has_role(self, group_name):
        """Superusers hold every role. Everyone else needs to be in the group (name match ignores case)."""
        if not self.is_active:
            return False
        return self.is_superuser or group_name.lower() in self._group_names()

    @property
    def is_reviewer(self):
        """Reviews onboarding applications and sees the member directory."""
        return self._has_role(REVIEW_GROUP)

    @property
    def is_recruiter(self):
        """Posts openings, sees the people applying and runs the hiring pipeline."""
        return self._has_role(RECRUITER_GROUP)

    @property
    def is_board(self):
        """Chairman and directors: overview of performance, finance and members."""
        return self._has_role(BOARD_GROUP)

    @property
    def has_staff_role(self):
        return self.is_reviewer or self.is_recruiter or self.is_board

    @property
    def can_post_news(self):
        return self.is_recruiter or self.is_board

    def _application(self):
        if not hasattr(self, "_application_cache"):
            from applications.models import Application

            self._application_cache = Application.objects.filter(applicant=self).first()
        return self._application_cache

    @property
    def is_approved_investor(self):
        app = self._application()
        return bool(app and app.application_type == "investor" and app.status == "approved")

    @property
    def is_approved_member(self):
        app = self._application()
        return bool(app and app.application_type == "job" and app.status == "approved")

    @property
    def is_approved_applicant(self):
        """Approved as either an investor or a job applicant."""
        return self.is_approved_investor or self.is_approved_member

    @property
    def can_use_feed(self):
        return self.is_approved_applicant or self.has_staff_role

    @property
    def role_label(self):
        if self.is_superuser:
            return "Administrator"
        for flag, label in ((self.is_board, "Board"), (self.is_reviewer, "Reviewer"), (self.is_recruiter, "Recruiter")):
            if flag:
                return label
        if self.is_approved_investor:
            return "Investor"
        if self.is_approved_member:
            return "Job applicant"
        return "Applicant"

    def __str__(self):
        return self.get_full_name() or self.email


class AuditLog(models.Model):
    """Who opened or changed sensitive data, and from where."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=60, db_index=True)
    target = models.CharField(max_length=200, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.target}"
