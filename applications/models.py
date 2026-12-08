import uuid

from django.conf import settings
from django.db import models

from accounts.crypto import EncryptedCharField, EncryptedDateField, EncryptedTextField

PROVINCES = [
    ("bougainville", "Autonomous Region of Bougainville"),
    ("central", "Central"),
    ("chimbu", "Chimbu"),
    ("east_new_britain", "East New Britain"),
    ("east_sepik", "East Sepik"),
    ("eastern_highlands", "Eastern Highlands"),
    ("enga", "Enga"),
    ("gulf", "Gulf"),
    ("hela", "Hela"),
    ("jiwaka", "Jiwaka"),
    ("madang", "Madang"),
    ("manus", "Manus"),
    ("milne_bay", "Milne Bay"),
    ("morobe", "Morobe"),
    ("ncd", "National Capital District"),
    ("new_ireland", "New Ireland"),
    ("oro", "Oro (Northern)"),
    ("sandaun", "Sandaun (West Sepik)"),
    ("southern_highlands", "Southern Highlands"),
    ("west_new_britain", "West New Britain"),
    ("western", "Western"),
    ("western_highlands", "Western Highlands"),
    ("overseas", "Outside Papua New Guinea"),
]


def document_path(instance, filename):
    # Random file name: the original name is kept in Document.original_name, never on disk.
    return f"applications/{instance.application.applicant_id}/{uuid.uuid4().hex}.pdf"


class Category(models.Model):
    """A line of business (mining, agriculture, forestry...). Applicants pick the ones that fit them."""

    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=80, unique=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class Application(models.Model):
    class Type(models.TextChoices):
        JOB = "job", "Member (job applicant)"
        INVESTOR = "investor", "Investor"

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        INFO_REQUESTED = "info_requested", "More information requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Not approved"

    class Qualification(models.TextChoices):
        GRADE_12 = "grade_12", "Grade 12"
        CERTIFICATE = "certificate", "Certificate"
        DIPLOMA = "diploma", "Diploma"
        DEGREE = "degree", "Bachelor’s degree"
        POSTGRAD = "postgrad", "Postgraduate degree"

    class InvestorType(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        COMPANY = "company", "Company or organisation"

    class InvestmentRange(models.TextChoices):
        UNDER_100K = "under_100k", "Under K100,000"
        R100K_500K = "100k_500k", "K100,000 to K500,000"
        R500K_2M = "500k_2m", "K500,000 to K2 million"
        OVER_2M = "over_2m", "Over K2 million"

    EDITABLE_STATUSES = (Status.SUBMITTED, Status.INFO_REQUESTED)
    REVIEWABLE_STATUSES = (Status.SUBMITTED, Status.UNDER_REVIEW)

    applicant = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="application")
    application_type = models.CharField(max_length=10, choices=Type.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    # Incremented each time the applicant resubmits after a request for information.
    # Votes only count within the current round.
    round = models.PositiveSmallIntegerField(default=1)

    # Shared details
    full_name = models.CharField(max_length=150)
    phone = EncryptedCharField()
    date_of_birth = EncryptedDateField()
    address = EncryptedTextField("Postal or residential address")
    province = models.CharField(max_length=30, choices=PROVINCES)

    # Member (job) details
    course_category = models.CharField("Course category", max_length=60, blank=True)
    position_applied = models.CharField("Position applied for", max_length=150, blank=True)
    highest_qualification = models.CharField(max_length=20, choices=Qualification.choices, blank=True)
    years_experience = models.PositiveSmallIntegerField("Years of experience", null=True, blank=True)

    # Investor details
    investor_type = models.CharField(max_length=12, choices=InvestorType.choices, blank=True)
    organisation_name = models.CharField(max_length=200, blank=True)
    investment_range = models.CharField(max_length=12, choices=InvestmentRange.choices, blank=True)
    source_of_funds = EncryptedTextField(blank=True)

    categories = models.ManyToManyField(
        Category, blank=True, related_name="applications", verbose_name="Categories",
        help_text="Choose every line of business that applies to you.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.full_name} ({self.get_application_type_display()})"

    @property
    def is_job(self):
        return self.application_type == self.Type.JOB

    @property
    def is_editable(self):
        return self.status in self.EDITABLE_STATUSES

    @property
    def is_reviewable(self):
        return self.status in self.REVIEWABLE_STATUSES

    def summary_rows(self):
        def show(value):
            return "—" if value in (None, "") else value

        rows = [
            ("Full name", self.full_name),
            ("Phone", self.phone),
            ("Date of birth", self.date_of_birth),
            ("Address", self.address),
            ("Province", self.get_province_display()),
        ]
        if self.is_job:
            rows += [
                ("Course category", self.course_category or None),
                ("Position applied for", self.position_applied),
                ("Highest qualification", self.get_highest_qualification_display()),
                ("Years of experience", self.years_experience),
            ]
        else:
            rows += [
                ("Applying as", self.get_investor_type_display()),
                ("Organisation", self.organisation_name),
                ("Investment range", self.get_investment_range_display()),
                ("Source of funds", self.source_of_funds),
            ]
        rows.append(("Categories", self.category_names() or None))
        return [(label, show(value)) for label, value in rows]

    def recruiter_rows(self):
        """What a recruiter may see. Job applicants: everything on file. Investors: business details
        only, because bank statements and personal details stay with the reviewers."""
        if self.is_job:
            return self.summary_rows()
        wanted = {"Full name", "Applying as", "Organisation", "Investment range", "Categories"}
        return [row for row in self.summary_rows() if row[0] in wanted]

    def category_names(self):
        return ", ".join(c.name for c in self.categories.all())


class Document(models.Model):
    class Type(models.TextChoices):
        # Job applicants
        CV = "cv", "Resume or CV"
        COVER_LETTER = "cover_letter", "Cover letter"
        # Investors
        COMPANY_PROFILE = "company_profile", "Company profile"
        PROOF_FUNDS = "proof_funds", "Proof of funds (bank statement)"
        IPA_CERT = "ipa_cert", "IPA certificate"
        BUSINESS_NAME_CERT = "business_name_cert", "Certificate of business or company name"
        OTHER = "other", "Other supporting document"
        # Older uploads only. No longer offered on the forms.
        ID = "id", "Identification (older uploads)"
        QUALIFICATION = "qualification", "Qualification or certificate (older uploads)"
        COMPANY_REG = "company_reg", "Company registration (older uploads)"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField("Document type", max_length=20, choices=Type.choices)
    file = models.FileField(upload_to=document_path)
    original_name = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["doc_type", "uploaded_at"]

    def __str__(self):
        return f"{self.get_doc_type_display()} for {self.application}"


JOB_DOC_TYPES = ("cv", "cover_letter")
INVESTOR_DOC_TYPES = ("company_profile", "proof_funds", "ipa_cert", "business_name_cert", "other")


def allowed_doc_types(application_type):
    """Document types an applicant may upload, in the order they are offered."""
    return JOB_DOC_TYPES if application_type == Application.Type.JOB else INVESTOR_DOC_TYPES


def required_doc_types(application_type, investor_type=None):
    """Document types (plain strings) that must be present before an application can be submitted.

    Job applicants: resume and cover letter. Investors: proof of funds always; companies also
    give their company profile, IPA certificate and business or company name certificate.
    """
    if application_type == Application.Type.JOB:
        return set(JOB_DOC_TYPES)
    required = {"proof_funds"}
    if investor_type == Application.InvestorType.COMPANY:
        required |= {"company_profile", "ipa_cert", "business_name_cert"}
    return required


class Review(models.Model):
    class Decision(models.TextChoices):
        APPROVE = "approve", "Approve"
        REJECT = "reject", "Do not approve"
        REQUEST_INFO = "request_info", "Request more information"

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reviews_given")
    round = models.PositiveSmallIntegerField(default=1)
    decision = models.CharField(max_length=15, choices=Decision.choices)
    comment = models.TextField("Internal comment", blank=True, help_text="Visible to the review committee only.")
    message_to_applicant = models.TextField(
        blank=True, help_text="Shown to the applicant. Required when requesting more information."
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [
            models.UniqueConstraint(fields=["application", "reviewer", "round"], name="one_vote_per_reviewer_per_round")
        ]

    def __str__(self):
        return f"{self.reviewer} – {self.get_decision_display()} ({self.application})"
