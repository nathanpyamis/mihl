from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.crypto import EncryptedCharField, EncryptedDecimalField, EncryptedTextField


class ShareApplication(models.Model):
    """The MIHL share purchase application form (personal, or group/enterprise)."""

    class Kind(models.TextChoices):
        PERSONAL = "personal", "Personal purchase"
        GROUP = "group", "Group or enterprise purchase"

    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Waiting for the Board"
        APPROVED = "approved", "Approved"
        DISAPPROVED = "disapproved", "Not approved"
        COMPLETED = "completed", "Payment received"

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"

    applicant = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="share_applications")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SUBMITTED, db_index=True)

    # Type 1: personal purchase
    full_name = models.CharField(max_length=150, blank=True)
    gender = models.CharField(max_length=6, choices=Gender.choices, blank=True)
    occupation = models.CharField(max_length=150, blank=True)
    residential_address = EncryptedTextField("Current residential address", blank=True)
    father_village = EncryptedTextField("Father’s village, ward, LLG, district", blank=True)
    mother_village = EncryptedTextField("Mother’s village, ward, LLG, district", blank=True)

    # Type 2: group or enterprise purchase
    business_name = models.CharField("Full name of business or organisation", max_length=200, blank=True)
    nature_of_business = models.CharField(max_length=200, blank=True)
    ipa_number = models.CharField("IPA registration number", max_length=60, blank=True)
    street_address = EncryptedTextField(blank=True)
    contact_person = models.CharField(max_length=150, blank=True)

    # Both types
    phone = EncryptedCharField("Phone numbers")  # for a group: the contact person's phone numbers
    postal_address = EncryptedTextField()
    email = models.EmailField("Email address")
    number_of_shares = models.PositiveIntegerField("Number of shares to purchase")
    total_value = EncryptedDecimalField("Total share purchase value (K)")
    payment_date = models.DateField("Date of payment")

    # Official use only
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, help_text="Shown to the applicant.")
    payment_confirmed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} {self.display_name}"

    @property
    def reference(self):
        year = (self.created_at or timezone.now()).year
        return f"SH-{year}-{self.pk or 0:05d}"

    @property
    def display_name(self):
        return self.business_name if self.kind == self.Kind.GROUP else self.full_name

    @property
    def is_group(self):
        return self.kind == self.Kind.GROUP

    @property
    def is_editable(self):
        return self.status == self.Status.SUBMITTED

    def detail_rows(self):
        """Label and value pairs in the order of the paper form."""
        if self.is_group:
            rows = [
                ("Full name of business or organisation", self.business_name),
                ("Nature of business", self.nature_of_business),
                ("IPA registration no", self.ipa_number),
                ("Street address", self.street_address),
                ("Postal address", self.postal_address),
                ("Contact person", self.contact_person),
                ("Contact phone numbers", self.phone),
                ("Email address", self.email),
            ]
        else:
            rows = [
                ("Full name", self.full_name),
                ("Gender", self.get_gender_display()),
                ("Occupation", self.occupation),
                ("Current residential address", self.residential_address),
                ("Father’s village, ward, LLG, district", self.father_village),
                ("Mother’s village, ward, LLG, district", self.mother_village),
                ("Phone numbers", self.phone),
                ("Postal address", self.postal_address),
                ("Email address", self.email),
            ]
        rows += [
            ("Number of shares to purchase", f"{self.number_of_shares:,}"),
            ("Total share purchase value", f"K{self.total_value:,.2f}"),
            ("Date of payment", self.payment_date.strftime("%d %B %Y")),
        ]
        return rows
