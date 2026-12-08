from django.contrib import admin, messages
from django.utils import timezone

from accounts.admin_utils import EncryptedFieldsAdminMixin

from .ledger import ApprovalError, LedgerLocked
from .models import (
    CapitalCall, Commitment, Deposit, Expense, ExpenseCategory, FinanceSnapshot, Holding, NewsPost, PortfolioSnapshot, ReportJob,
    ValuationRecord, VaultDocument,
)


class NoDeleteMixin:
    """Money records are never deleted from the admin."""

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop("delete_selected", None)
        return actions


class ReadOnlyMixin(NoDeleteMixin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class MakerCheckerMixin:
    """Two separate permissions: `submit_*` prepares a change, `approve_*` decides it (and never on your own work)."""

    submit_perm = ""
    approve_perm = ""

    def has_submit_permission(self, request):
        return request.user.has_perm(self.submit_perm)

    def has_approve_permission(self, request):
        return request.user.has_perm(self.approve_perm)

    def _run(self, request, queryset, step, done_text):
        done = 0
        for obj in queryset:
            try:
                step(obj)
                done += 1
            except (ApprovalError, LedgerLocked) as exc:
                self.message_user(request, f"{obj}: {exc}", messages.ERROR)
        if done:
            self.message_user(request, f"{done} {done_text}.", messages.SUCCESS)


@admin.register(Holding)
class HoldingAdmin(MakerCheckerMixin, NoDeleteMixin, EncryptedFieldsAdminMixin, admin.ModelAdmin):
    submit_perm, approve_perm = "investors.submit_valuation", "investors.approve_valuation"
    list_display = ("name", "investor", "asset_class", "approval", "current_value", "proposed_value", "as_of")
    list_filter = ("approval", "asset_class")
    search_fields = ("name", "investor__email")
    autocomplete_fields = ("investor",)
    actions = ["approve_changes", "reject_changes"]

    ADD_FIELDS = ("investor", "name", "asset_class", "amount_invested", "current_value", "as_of")
    LOCKED = ("investor", "name", "asset_class", "amount_invested", "current_value", "as_of", "approval", "created_by",
              "approved_by", "proposed_by", "proposed_at")

    def get_fields(self, request, obj=None):
        return self.ADD_FIELDS if obj is None else self.ADD_FIELDS + (
            "approval", "created_by", "approved_by", "proposed_value", "proposal_note", "proposed_by", "proposed_at")

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return ()
        locked = set(self.LOCKED)
        if obj.approval == Holding.Approval.APPROVED and self.has_submit_permission(request):
            return tuple(locked)  # only the proposed value and its note stay editable
        return tuple(locked | {"proposed_value", "proposal_note"})

    def save_model(self, request, obj, form, change):
        if not change:
            obj.approval, obj.created_by = Holding.Approval.PENDING, request.user
            super().save_model(request, obj, form, change)
            return
        if "proposed_value" in form.changed_data or "proposal_note" in form.changed_data:
            if obj.proposed_value is None:
                obj.proposed_by = obj.proposed_at = None
                obj.proposal_note = ""
            else:
                obj.proposed_by, obj.proposed_at = request.user, timezone.now()
        obj._transition = True
        super().save_model(request, obj, form, change)

    @admin.action(description="Approve selected holdings and valuations (checker)", permissions=["approve"])
    def approve_changes(self, request, queryset):
        self._run(request, queryset, lambda h: h.approve(request.user), "item(s) approved")

    @admin.action(description="Reject selected holdings and valuations (checker)", permissions=["approve"])
    def reject_changes(self, request, queryset):
        self._run(request, queryset, lambda h: h.reject(request.user), "item(s) rejected")


@admin.register(ValuationRecord)
class ValuationRecordAdmin(ReadOnlyMixin, EncryptedFieldsAdminMixin, admin.ModelAdmin):
    list_display = ("holding", "previous_value", "new_value", "proposed_by", "approved_by", "approved_at")
    search_fields = ("holding__name",)


@admin.register(PortfolioSnapshot)
class PortfolioSnapshotAdmin(NoDeleteMixin, EncryptedFieldsAdminMixin, admin.ModelAdmin):
    list_display = ("investor", "as_of")
    autocomplete_fields = ("investor",)

    def has_change_permission(self, request, obj=None):
        return False  # new points can be added; existing ones never change


@admin.register(FinanceSnapshot)
class FinanceSnapshotAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("period_end", "source", "created_by", "created_at")
    fields = ("period_end", "source", "created_by", "created_at", "data")
    readonly_fields = fields


@admin.register(ReportJob)
class ReportJobAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ("kind", "status", "requested_by", "created_at", "finished_at")
    list_filter = ("kind", "status")
    readonly_fields = ("kind", "status", "requested_by", "snapshot", "filename", "error", "created_at", "started_at", "finished_at")
    exclude = ("file",)


@admin.register(VaultDocument)
class VaultDocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "investor", "document_date")
    list_filter = ("category",)
    search_fields = ("title", "investor__email")
    autocomplete_fields = ("investor",)


class CapitalCallInline(EncryptedFieldsAdminMixin, admin.TabularInline):
    model = CapitalCall
    extra = 0
    can_delete = False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Commitment)
class CommitmentAdmin(NoDeleteMixin, EncryptedFieldsAdminMixin, admin.ModelAdmin):
    list_display = ("title", "investor", "created_at")
    search_fields = ("title", "investor__email")
    autocomplete_fields = ("investor",)
    inlines = [CapitalCallInline]


@admin.register(Deposit)
class DepositAdmin(MakerCheckerMixin, NoDeleteMixin, EncryptedFieldsAdminMixin, admin.ModelAdmin):
    submit_perm, approve_perm = "investors.submit_deposit", "investors.approve_deposit"
    list_display = ("id", "investor", "commitment", "bank_reference", "status", "submitted_by", "approved_by", "created_at")
    list_filter = ("status",)
    search_fields = ("investor__email", "bank_reference")
    actions = ["submit_for_approval", "approve_deposits", "reject_deposits", "reverse_deposits"]
    SYSTEM = ("status", "submitted_by", "submitted_at", "approved_by", "confirmed_at", "reversal_of", "created_at")

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return self.SYSTEM
        # Once a deposit exists, only the actions below can move it. A pending one may still get its details corrected.
        if obj.status == Deposit.Status.PENDING:
            return self.SYSTEM
        return self.SYSTEM + ("investor", "commitment", "call", "amount", "bank_reference", "proof")

    @admin.action(description="Checked against the bank statement: submit for approval (maker)", permissions=["submit"])
    def submit_for_approval(self, request, queryset):
        self._run(request, queryset, lambda d: d.submit_for_approval(request.user), "deposit(s) submitted for approval")

    @admin.action(description="Approve and confirm payment received (checker)", permissions=["approve"])
    def approve_deposits(self, request, queryset):
        self._run(request, queryset, lambda d: d.approve(request.user), "deposit(s) confirmed")

    @admin.action(description="Reject selected deposits (checker)", permissions=["approve"])
    def reject_deposits(self, request, queryset):
        self._run(request, queryset, lambda d: d.reject(request.user), "deposit(s) rejected")

    @admin.action(description="Create a reversing entry for confirmed deposits (maker)", permissions=["submit"])
    def reverse_deposits(self, request, queryset):
        self._run(request, queryset, lambda d: d.make_reversal(request.user), "reversing entr(ies) created, now waiting to be checked")


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(NoDeleteMixin, admin.ModelAdmin):
    list_display = ("name", "sort_order", "is_active")
    list_editable = ("sort_order", "is_active")
    search_fields = ("name",)


@admin.register(Expense)
class ExpenseAdmin(MakerCheckerMixin, NoDeleteMixin, EncryptedFieldsAdminMixin, admin.ModelAdmin):
    submit_perm, approve_perm = "investors.submit_expense", "investors.approve_expense"
    list_display = ("spent_on", "category", "description", "supplier", "amount", "status", "created_by", "approved_by")
    list_filter = ("status", "category", "spent_on")
    actions = ["approve_expenses", "reject_expenses", "reverse_expenses"]
    SYSTEM = ("status", "created_by", "approved_by", "approved_at", "reversal_of", "created_at")

    def get_fields(self, request, obj=None):
        base = ("spent_on", "category", "description", "supplier", "amount", "receipt")
        return base if obj is None else base + self.SYSTEM

    def get_readonly_fields(self, request, obj=None):
        if obj is None or obj.status == Expense.Status.PENDING:
            return self.SYSTEM
        return self.SYSTEM + ("spent_on", "category", "description", "supplier", "amount", "receipt")

    def save_model(self, request, obj, form, change):
        obj.created_by = request.user  # whoever last touched it is the maker, so they cannot approve it
        super().save_model(request, obj, form, change)

    @admin.action(description="Approve selected expenses (checker)", permissions=["approve"])
    def approve_expenses(self, request, queryset):
        self._run(request, queryset, lambda e: e.approve(request.user), "expense(s) approved")

    @admin.action(description="Reject selected expenses (checker)", permissions=["approve"])
    def reject_expenses(self, request, queryset):
        self._run(request, queryset, lambda e: e.reject(request.user), "expense(s) rejected")

    @admin.action(description="Create a reversing entry for approved expenses (maker)", permissions=["submit"])
    def reverse_expenses(self, request, queryset):
        self._run(request, queryset, lambda e: e.make_reversal(request.user), "reversing entr(ies) created, now waiting for approval")


@admin.register(NewsPost)
class NewsPostAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "author", "is_published", "published_at", "meeting_at")
    list_filter = ("kind", "is_published")
    search_fields = ("title",)
