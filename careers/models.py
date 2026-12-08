from django.conf import settings
from django.db import models
from django.db.models import Avg, F
from django.utils import timezone

from accounts.crypto import EncryptedDecimalField


class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Vacancy(models.Model):
    class Level(models.TextChoices):
        ENTRY = "entry", "Entry level"
        MID = "mid", "Mid level"
        SENIOR = "senior", "Senior"
        EXECUTIVE = "executive", "Executive"

    class EmploymentType(models.TextChoices):
        FULL_TIME = "full_time", "Full time"
        PART_TIME = "part_time", "Part time"
        CONTRACT = "contract", "Contract"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft (hidden)"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    title = models.CharField(max_length=150)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="vacancies")
    location = models.CharField(max_length=120)
    level = models.CharField("Experience level", max_length=12, choices=Level.choices)
    employment_type = models.CharField(max_length=12, choices=EmploymentType.choices, default=EmploymentType.FULL_TIME)
    description = models.TextField()
    requirements = models.TextField(blank=True)
    class Audience(models.TextChoices):
        JOB = "job", "Job applicants only"
        INVESTOR = "investor", "Investors only"
        BOTH = "both", "Job applicants and investors"

    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT, db_index=True)
    audience = models.CharField(
        "Who can apply", max_length=8, choices=Audience.choices, default=Audience.JOB, db_index=True
    )
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    closes_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "vacancies"

    def __str__(self):
        return self.title

    @property
    def is_open(self):
        return self.status == self.Status.OPEN and (self.closes_on is None or self.closes_on >= timezone.localdate())

    def accepts(self, application_type):
        """True when someone of this account type (job or investor) is allowed to apply."""
        return self.audience in (self.Audience.BOTH, application_type)

    @classmethod
    def open_vacancies(cls, audience=None):
        """Open openings that have not passed their closing date. `audience` is "job" or "investor"."""
        today = timezone.localdate()
        found = cls.objects.filter(status=cls.Status.OPEN).filter(
            models.Q(closes_on__isnull=True) | models.Q(closes_on__gte=today)
        )
        if audience:
            found = found.filter(audience__in=[audience, cls.Audience.BOTH])
        return found


class PortfolioLink(models.Model):
    """A link on a member's profile (portfolio site, LinkedIn, GitHub and so on)."""

    member = models.ForeignKey("applications.Application", on_delete=models.CASCADE, related_name="links")
    label = models.CharField(max_length=80)
    url = models.URLField(max_length=300)

    def __str__(self):
        return self.label


class JobApplication(models.Model):
    class Stage(models.TextChoices):
        APPLIED = "applied", "Applied"
        SCREENING = "screening", "Screening"
        INTERVIEW = "interview", "Interview"
        ASSESSMENT = "assessment", "Assessment"
        OFFER = "offer", "Offer"
        HIRED = "hired", "Hired"
        REJECTED = "rejected", "Not selected"

    vacancy = models.ForeignKey(Vacancy, on_delete=models.PROTECT, related_name="applications")
    member = models.ForeignKey("applications.Application", on_delete=models.CASCADE, related_name="job_applications")
    stage = models.CharField(max_length=12, choices=Stage.choices, default=Stage.APPLIED, db_index=True)
    cover_note = models.TextField(blank=True, help_text="Optional message to the hiring team.")
    # Investors only: the amount they would like to put in.
    proposed_amount = EncryptedDecimalField("Amount you would like to invest (K)", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["vacancy", "member"], name="one_application_per_vacancy")]

    def __str__(self):
        return f"{self.member.full_name} for {self.vacancy}"

    def average_score(self):
        scores = list(self.scores.all())
        if not scores:
            return None
        return round(sum(s.total for s in scores) / len(scores), 1)


class ApplicationScore(models.Model):
    """One reviewer's resume score: three criteria, each 1 to 5 (total out of 15)."""

    RATINGS = [(i, str(i)) for i in range(1, 6)]

    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="scores")
    scorer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    skills = models.PositiveSmallIntegerField("Skills match", choices=RATINGS)
    experience = models.PositiveSmallIntegerField("Relevant experience", choices=RATINGS)
    education = models.PositiveSmallIntegerField("Education and certificates", choices=RATINGS)
    comment = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["application", "scorer"], name="one_score_per_scorer")]

    @property
    def total(self):
        return self.skills + self.experience + self.education


class ApplicationNote(models.Model):
    """Internal team note. Candidates never see these."""

    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class StageChange(models.Model):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="stage_changes")
    from_stage = models.CharField(max_length=12, choices=JobApplication.Stage.choices)
    to_stage = models.CharField(max_length=12, choices=JobApplication.Stage.choices)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
