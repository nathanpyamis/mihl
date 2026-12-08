import json
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from accounts.crypto import EncryptedCharField, EncryptedDecimalField, EncryptedTextField
from applications.validators import validate_pdf

from .ledger import ApprovalError, LedgerLocked, LedgerModel, require_different_people

ZERO = Decimal("0")


def vault_path(instance, filename):
    return f"vault/{uuid.uuid4().hex}.pdf"


def proof_path(instance, filename):
    return f"deposits/{instance.investor_id}/{uuid.uuid4().hex}.pdf"


def news_path(instance, filename):
    return f"news/{uuid.uuid4().hex}.pdf"


def receipt_path(instance, filename):
    return f"expenses/{uuid.uuid4().hex}.pdf"


def report_path(instance, filename):
    return f"reports/{uuid.uuid4().hex}.pdf"


# ---------------------------------------------------------------------------------------------
# Money records. All amounts are Decimal values (never floats). They are stored encrypted, so the
# database column is text, and EncryptedDecimalField turns it back into Decimal when it is read.
# ---------------------------------------------------------------------------------------------

class Holding(LedgerModel):
    """One position in an investor's portfolio.

    A new holding, and every change to its value, needs a maker and a checker before it counts
    in any total. The approved value cannot be edited directly.
    """

    class AssetClass(models.TextChoices):
        AGRICULTURE = "agriculture", "Agriculture"
        PROPERTY = "property", "Property"
        ENERGY = "energy", "Energy"
        LOGISTICS = "logistics", "Logistics"
        FINANCIAL = "financial", "Financial services"
        MINING_SERVICES = "mining_services", "Mining services"
        CASH = "cash", "Cash and equivalents"
        OTHER = "other", "Other"

    class Approval(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    investor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="holdings")
    name = models.CharField(max_length=120)
    asset_class = models.CharField(max_length=20, choices=AssetClass.choices)
    amount_invested = EncryptedDecimalField()
    current_value = EncryptedDecimalField()
    as_of = models.DateField(default=timezone.localdate, help_text="Date of the current value.")

    # Maker-checker state. Existing rows default to approved so old data keeps counting.
    approval = models.CharField(max_length=10, choices=Approval.choices, default=Approval.APPROVED, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    proposed_value = EncryptedDecimalField(null=True, blank=True, help_text="A new value waiting for a second person to approve.")
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    proposed_at = models.DateTimeField(null=True, blank=True)
    proposal_note = models.CharField(max_length=200, blank=True, help_text="Why the value changed (valuation report, date, source).")

    class Meta:
        ordering = ["name"]
        permissions = [
            ("submit_valuation", "Can add holdings and propose valuations (maker)"),
            ("approve_valuation", "Can approve or reject holdings and valuations (checker)"),
        ]

    def __str__(self):
        return f"{self.name} ({self.investor})"

    def clean(self):
        for label, value in (("Amount invested", self.amount_invested), ("Current value", self.current_value), ("Proposed value", self.proposed_value)):
            if isinstance(value, Decimal) and value < 0:
                raise ValidationError(f"{label} cannot be negative.")

    def save(self, *args, **kwargs):
        if self.pk and not getattr(self, "_transition", False):
            before = type(self).objects.get(pk=self.pk)
            if before.amount_invested != self.amount_invested or before.current_value != self.current_value:
                raise LedgerLocked("An approved value cannot be edited. Propose a new value and have a second person approve it.")
        super().save(*args, **kwargs)

    # ----- maker -----
    def propose_value(self, user, value, note=""):
        if self.approval != self.Approval.APPROVED:
            raise ApprovalError("Only an approved holding can get a new value.")
        value = Decimal(str(value))
        if value < 0:
            raise ApprovalError("A value cannot be negative.")
        self.proposed_value, self.proposed_by, self.proposed_at, self.proposal_note = value, user, timezone.now(), note[:200]
        self._transition = True
        self.save()

    # ----- checker -----
    def pending_kind(self):
        if self.approval == self.Approval.PENDING:
            return "new"
        if self.approval == self.Approval.APPROVED and self.proposed_value is not None:
            return "value"
        return None

    def approve(self, checker):
        kind = self.pending_kind()
        if kind == "new":
            require_different_people(self.created_by, checker, "This holding")
            self.approval, self.approved_by = self.Approval.APPROVED, checker
            self._transition = True
            self.save()
            self.record_snapshot()
        elif kind == "value":
            require_different_people(self.proposed_by, checker, "This valuation")
            ValuationRecord.objects.create(
                holding=self, previous_value=self.current_value, new_value=self.proposed_value,
                proposed_by=self.proposed_by, approved_by=checker, note=self.proposal_note,
            )
            self.current_value, self.as_of, self.approved_by = self.proposed_value, timezone.localdate(), checker
            self.proposed_value = self.proposed_by = self.proposed_at = None
            self.proposal_note = ""
            self._transition = True
            self.save()
            self.record_snapshot()
        else:
            raise ApprovalError("Nothing is waiting for approval on this holding.")

    def reject(self, checker):
        kind = self.pending_kind()
        if kind == "new":
            self.approval, self.approved_by = self.Approval.REJECTED, checker
        elif kind == "value":
            self.proposed_value = self.proposed_by = self.proposed_at = None
            self.proposal_note = ""
        else:
            raise ApprovalError("Nothing is waiting for approval on this holding.")
        self._transition = True
        self.save()

    def record_snapshot(self):
        """Today's portfolio total for this investor, from approved holdings only."""
        total = sum(
            (h.current_value for h in Holding.objects.filter(investor=self.investor, approval=self.Approval.APPROVED)), ZERO
        )
        snap, created = PortfolioSnapshot.objects.get_or_create(
            investor=self.investor, as_of=timezone.localdate(), defaults={"total_value": total}
        )
        if not created:
            snap.total_value = total
            snap._transition = True
            snap.save()


class ValuationRecord(LedgerModel):
    """Append-only history of approved valuation changes."""

    holding = models.ForeignKey(Holding, on_delete=models.PROTECT, related_name="valuations")
    previous_value = EncryptedDecimalField()
    new_value = EncryptedDecimalField()
    proposed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=200, blank=True)
    approved_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-approved_at"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise LedgerLocked("Valuation history cannot be edited.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.holding}: {self.previous_value} to {self.new_value}"


class PortfolioSnapshot(LedgerModel):
    """Total portfolio value of one investor on a date. These points draw the investor's chart."""

    investor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="snapshots")
    as_of = models.DateField()
    total_value = EncryptedDecimalField()

    class Meta:
        ordering = ["as_of"]
        constraints = [models.UniqueConstraint(fields=["investor", "as_of"], name="one_snapshot_per_day")]

    def save(self, *args, **kwargs):
        if self.pk and not getattr(self, "_transition", False):
            raise LedgerLocked("A snapshot cannot be edited.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.investor} {self.as_of}"


class Commitment(LedgerModel):
    investor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="commitments")
    title = models.CharField(max_length=150)
    committed_amount = EncryptedDecimalField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.investor})"


class CapitalCall(LedgerModel):
    commitment = models.ForeignKey(Commitment, on_delete=models.PROTECT, related_name="calls")
    amount = EncryptedDecimalField()
    due_date = models.DateField()
    notes = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date"]

    def __str__(self):
        return f"Call due {self.due_date} for {self.commitment}"


class Deposit(LedgerModel):
    """A payment from an investor.

    Flow: the investor records it (pending) -> a maker checks the bank statement and submits it
    -> a different person, the checker, approves it (confirmed) or rejects it.
    Confirmed and rejected deposits are locked. A mistake is fixed with a reversing entry.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for checking"
        SUBMITTED = "submitted", "Waiting for approval"
        CONFIRMED = "confirmed", "Confirmed"
        REJECTED = "rejected", "Rejected"

    investor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="deposits")
    commitment = models.ForeignKey(Commitment, on_delete=models.PROTECT, related_name="deposits")
    call = models.ForeignKey(CapitalCall, null=True, blank=True, on_delete=models.PROTECT, related_name="deposits")
    amount = EncryptedDecimalField(help_text="Always positive, except on a reversing entry.")
    bank_reference = models.CharField("Bank transfer reference", max_length=80)
    proof = models.FileField("Proof of payment (PDF)", upload_to=proof_path, null=True, blank=True, validators=[validate_pdf])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reversal_of = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal")

    LOCKED = (Status.SUBMITTED, Status.CONFIRMED, Status.REJECTED)

    class Meta:
        ordering = ["-created_at"]
        permissions = [
            ("submit_deposit", "Can check deposits and submit them for approval (maker)"),
            ("approve_deposit", "Can approve or reject deposits (checker)"),
        ]

    def __str__(self):
        return f"Deposit {self.pk} ({self.investor})"

    def clean(self):
        if isinstance(self.amount, Decimal) and self.amount <= 0 and not self.reversal_of_id:
            raise ValidationError({"amount": "Enter an amount greater than zero."})

    def save(self, *args, **kwargs):
        if self.amount is not None and self.amount <= 0 and not self.reversal_of_id:
            raise LedgerLocked("A deposit must be greater than zero. Use a reversing entry to take money back out.")
        if self.pk and not getattr(self, "_transition", False):
            before = type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
            if before in self.LOCKED:
                raise LedgerLocked("A deposit that has been submitted for approval can no longer be edited.")
        super().save(*args, **kwargs)

    def _move(self, **changes):
        for name, value in changes.items():
            setattr(self, name, value)
        self._transition = True
        self.save()

    # ----- maker -----
    def submit_for_approval(self, maker):
        if self.status != self.Status.PENDING:
            raise ApprovalError("Only a deposit that is waiting for checking can be submitted.")
        self._move(status=self.Status.SUBMITTED, submitted_by=maker, submitted_at=timezone.now())

    def make_reversal(self, maker):
        """A new, negative entry that cancels a confirmed deposit once it is approved."""
        if self.status != self.Status.CONFIRMED:
            raise ApprovalError("Only a confirmed deposit can be reversed.")
        if self.amount <= 0 or hasattr(self, "reversal"):
            raise ApprovalError("This deposit is already reversed, or is itself a reversal.")
        return Deposit.objects.create(
            investor=self.investor, commitment=self.commitment, call=self.call, amount=-self.amount,
            bank_reference=f"REVERSAL of deposit {self.pk}", reversal_of=self,
        )

    # ----- checker -----
    def approve(self, checker):
        if self.status != self.Status.SUBMITTED:
            raise ApprovalError("Only a submitted deposit can be approved.")
        require_different_people(self.submitted_by, checker, "This deposit")
        self._move(status=self.Status.CONFIRMED, approved_by=checker, confirmed_at=timezone.now())

    def reject(self, checker):
        if self.status not in (self.Status.PENDING, self.Status.SUBMITTED):
            raise ApprovalError("This deposit has already been decided.")
        self._move(status=self.Status.REJECTED, approved_by=checker)


class ExpenseCategory(models.Model):
    name = models.CharField(max_length=60, unique=True)
    sort_order = models.PositiveSmallIntegerField(default=100)
    is_active = models.BooleanField(default=True, help_text="Untick to stop using a category without losing its history.")

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "expense categories"

    def __str__(self):
        return self.name


class Expense(LedgerModel):
    """Money MIHL spent: salaries, travel, rent, fees, project costs.

    One person records it (the maker), a different person approves it (the checker). Approved
    expenses are locked and cannot be deleted. A mistake is fixed with a reversing entry.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    spent_on = models.DateField("Date spent", default=timezone.localdate)
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    description = EncryptedCharField(max_length=200, help_text="What the money was for.")
    supplier = EncryptedCharField(max_length=120, blank=True, help_text="Who was paid.")
    amount = EncryptedDecimalField(help_text="Kina. Always positive, except on a reversing entry.")
    receipt = models.FileField("Receipt or invoice (PDF)", upload_to=receipt_path, null=True, blank=True, validators=[validate_pdf])
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    reversal_of = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal")

    class Meta:
        ordering = ["-spent_on", "-id"]
        permissions = [
            ("submit_expense", "Can record expenses (maker)"),
            ("approve_expense", "Can approve or reject expenses (checker)"),
        ]

    def __str__(self):
        return f"{self.spent_on} {self.category}: {self.amount}"

    def clean(self):
        if isinstance(self.amount, Decimal) and self.amount <= 0 and not self.reversal_of_id:
            raise ValidationError({"amount": "Enter an amount greater than zero."})

    def save(self, *args, **kwargs):
        if isinstance(self.amount, Decimal) and self.amount <= 0 and not self.reversal_of_id:
            raise LedgerLocked("An expense must be greater than zero. Use a reversing entry to cancel one.")
        if self.pk and not getattr(self, "_transition", False):
            before = type(self).objects.filter(pk=self.pk).values_list("status", flat=True).first()
            if before != self.Status.PENDING:
                raise LedgerLocked("An expense that has been decided can no longer be edited.")
        super().save(*args, **kwargs)

    def approve(self, checker):
        if self.status != self.Status.PENDING:
            raise ApprovalError("Only an expense that is waiting for approval can be approved.")
        require_different_people(self.created_by, checker, "This expense")
        self.status, self.approved_by, self.approved_at = self.Status.APPROVED, checker, timezone.now()
        self._transition = True
        self.save()

    def reject(self, checker):
        if self.status != self.Status.PENDING:
            raise ApprovalError("This expense has already been decided.")
        self.status, self.approved_by, self.approved_at = self.Status.REJECTED, checker, timezone.now()
        self._transition = True
        self.save()

    def make_reversal(self, maker):
        """A new negative entry that cancels this approved expense once a checker approves it."""
        if self.status != self.Status.APPROVED:
            raise ApprovalError("Only an approved expense can be reversed.")
        if self.amount <= 0 or hasattr(self, "reversal"):
            raise ApprovalError("This expense is already reversed, or is itself a reversal.")
        return Expense.objects.create(
            spent_on=timezone.localdate(), category=self.category, description=f"REVERSAL of expense {self.pk}",
            supplier=self.supplier, amount=-self.amount, reversal_of=self, created_by=maker,
        )


# ---------------------------------------------------------------------------------------------
# Frozen history and background reports
# ---------------------------------------------------------------------------------------------

class FinanceSnapshot(LedgerModel):
    """The Board's figures frozen on one date. Once written it never changes, so a trend line
    can be trusted years later even if holdings are valued differently afterwards."""

    class Source(models.TextChoices):
        AUTO = "auto", "Scheduled"
        MANUAL = "manual", "Requested by the Board"

    period_end = models.DateField(unique=True)
    data = EncryptedTextField(help_text="The frozen figures (JSON, encrypted).")
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.AUTO)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["period_end"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise LedgerLocked("A frozen snapshot cannot be edited.")
        if not isinstance(self.data, str):
            self.data = json.dumps(self.data)
        super().save(*args, **kwargs)

    @property
    def figures(self):
        return json.loads(self.data)

    def __str__(self):
        return f"Snapshot {self.period_end}"


class ReportJob(models.Model):
    """A job that runs in the background so the page does not wait for it."""

    class Kind(models.TextChoices):
        FREEZE = "freeze", "Freeze snapshot"
        BOARD_PDF = "board_pdf", "Board finance report (PDF)"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        DONE = "done", "Ready"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED, db_index=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    snapshot = models.ForeignKey(FinanceSnapshot, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    file = models.FileField(upload_to=report_path, null=True, blank=True)
    filename = models.CharField(max_length=120, blank=True)
    error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.get_status_display()})"


class VaultDocument(models.Model):
    class Category(models.TextChoices):
        STATEMENT = "statement", "Monthly statement"
        TAX = "tax", "Tax form"
        AGREEMENT = "agreement", "Investment agreement"
        ANNUAL = "annual_report", "Annual report"

    investor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="vault_documents",
        help_text="Leave empty to share the document with every approved investor (for example an annual report).",
    )
    category = models.CharField(max_length=20, choices=Category.choices)
    title = models.CharField(max_length=150)
    document_date = models.DateField(help_text="The statement month, tax year or report date.")
    file = models.FileField(upload_to=vault_path, validators=[validate_pdf])
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-document_date", "title"]

    def __str__(self):
        return self.title


class NewsPost(models.Model):
    class Kind(models.TextChoices):
        ANNOUNCEMENT = "announcement", "Company announcement"
        NOTICE = "notice", "Notice"
        QUARTERLY = "quarterly_letter", "Quarterly letter"
        MEETING = "meeting", "Shareholder meeting"

    # Shareholder matters are for investors, staff roles and the board. Job applicants see the rest.
    INVESTOR_ONLY_KINDS = ("quarterly_letter", "meeting")

    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.ANNOUNCEMENT)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    title = models.CharField(max_length=160)
    body = models.TextField()
    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(default=timezone.now)
    meeting_at = models.DateTimeField(null=True, blank=True, help_text="Meetings only.")
    meeting_location = models.CharField(max_length=160, blank=True)
    attachment = models.FileField(upload_to=news_path, null=True, blank=True, validators=[validate_pdf])

    class Meta:
        ordering = ["-published_at"]

    def __str__(self):
        return self.title
