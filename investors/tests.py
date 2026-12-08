from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from reports import jobs
from reports.finance import board_finance, freeze_snapshot, snapshot_figures

from .ledger import ApprovalError, LedgerLocked
from .models import CapitalCall, Commitment, Deposit, Expense, ExpenseCategory, FinanceSnapshot, Holding, PortfolioSnapshot, ReportJob


def person(email, *groups):
    user = User.objects.create_user(email, "pass-12345", first_name=email.split("@")[0], last_name="T")
    for name in groups:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    return user


class LedgerLockTests(TestCase):
    def setUp(self):
        self.inv = person("inv@example.com")
        self.maker, self.checker = person("maker@example.com"), person("checker@example.com")
        self.commitment = Commitment.objects.create(investor=self.inv, title="Fund", committed_amount=Decimal("1000"))
        self.deposit = Deposit.objects.create(investor=self.inv, commitment=self.commitment, amount=Decimal("250.50"), bank_reference="R1")

    def test_money_comes_back_as_decimal(self):
        self.assertIsInstance(Deposit.objects.get(pk=self.deposit.pk).amount, Decimal)
        self.assertEqual(Deposit.objects.get(pk=self.deposit.pk).amount, Decimal("250.50"))

    def test_nothing_in_the_books_can_be_deleted(self):
        for obj in (self.deposit, self.commitment):
            with self.assertRaises(LedgerLocked):
                obj.delete()
        with self.assertRaises(LedgerLocked):
            Deposit.objects.all().delete()
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            self.inv.delete()

    def test_zero_or_negative_deposit_is_refused_unless_it_is_a_reversal(self):
        with self.assertRaises(LedgerLocked):
            Deposit.objects.create(investor=self.inv, commitment=self.commitment, amount=Decimal("-5"), bank_reference="X")

    def test_deposit_follows_submit_then_approve_by_a_different_person(self):
        self.deposit.submit_for_approval(self.maker)
        with self.assertRaises(ApprovalError):
            self.deposit.approve(self.maker)  # same person
        self.deposit.approve(self.checker)
        self.deposit.refresh_from_db()
        self.assertEqual((self.deposit.status, self.deposit.approved_by, self.deposit.submitted_by), ("confirmed", self.checker, self.maker))
        self.assertIsNotNone(self.deposit.confirmed_at)

    def test_cannot_skip_the_maker_step(self):
        with self.assertRaises(ApprovalError):
            self.deposit.approve(self.checker)

    def test_confirmed_deposit_cannot_be_edited_but_can_be_reversed(self):
        self.deposit.submit_for_approval(self.maker)
        self.deposit.approve(self.checker)
        self.deposit.amount = Decimal("999")
        with self.assertRaises(LedgerLocked):
            self.deposit.save()
        reversal = self.deposit.make_reversal(self.maker)
        self.assertEqual((reversal.amount, reversal.status), (Decimal("-250.50"), "pending"))
        with self.assertRaises(ApprovalError):
            Deposit.objects.get(pk=self.deposit.pk).make_reversal(self.maker)  # only once
        reversal.submit_for_approval(self.maker)
        reversal.approve(self.checker)
        from .services import commitment_summary
        self.assertEqual(commitment_summary(self.inv)["total_outstanding"], Decimal("1000"))

    def test_pending_deposits_do_not_count_as_paid(self):
        from .services import commitment_summary
        self.assertEqual(commitment_summary(self.inv)["total_outstanding"], Decimal("1000"))


class MoneyTypingTests(TestCase):
    def test_text_assigned_to_a_money_field_becomes_decimal(self):
        h = Holding(name="X", asset_class="cash", amount_invested="1,000".replace(",", ""), current_value=1200)
        self.assertEqual((h.amount_invested, h.current_value), (Decimal("1000"), Decimal("1200")))
        h.clean()  # must not raise a TypeError when the admin hands over text

    def test_negative_amount_is_a_validation_error(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            Holding(name="X", asset_class="cash", amount_invested="-5", current_value="1").clean()


class HoldingApprovalTests(TestCase):
    def setUp(self):
        self.inv = person("inv@example.com")
        self.maker, self.checker = person("maker@example.com"), person("checker@example.com")
        self.holding = Holding.objects.create(investor=self.inv, name="Farm", asset_class="agriculture",
                                              amount_invested=Decimal("1000"), current_value=Decimal("1000"),
                                              approval=Holding.Approval.PENDING, created_by=self.maker)

    def test_new_holding_is_hidden_until_a_different_person_approves(self):
        self.assertEqual(board_finance()["value"], Decimal("0"))
        with self.assertRaises(ApprovalError):
            self.holding.approve(self.maker)
        self.holding.approve(self.checker)
        self.assertEqual(board_finance()["value"], Decimal("1000"))
        self.assertEqual(PortfolioSnapshot.objects.get(investor=self.inv).total_value, Decimal("1000"))

    def test_approved_value_cannot_be_edited_only_proposed(self):
        self.holding.approve(self.checker)
        holding = Holding.objects.get(pk=self.holding.pk)
        holding.current_value = Decimal("5000")
        with self.assertRaises(LedgerLocked):
            holding.save()
        holding = Holding.objects.get(pk=self.holding.pk)
        holding.propose_value(self.maker, "1500", "Valuation report")
        self.assertEqual(board_finance()["value"], Decimal("1000"))  # still the old value
        with self.assertRaises(ApprovalError):
            holding.approve(self.maker)
        holding.approve(self.checker)
        holding = Holding.objects.get(pk=self.holding.pk)
        self.assertEqual((holding.current_value, holding.proposed_value), (Decimal("1500"), None))
        record = holding.valuations.get()
        self.assertEqual((record.previous_value, record.new_value), (Decimal("1000"), Decimal("1500")))
        with self.assertRaises(LedgerLocked):
            record.delete()

    def test_rejecting_a_proposal_keeps_the_old_value(self):
        self.holding.approve(self.checker)
        holding = Holding.objects.get(pk=self.holding.pk)
        holding.propose_value(self.maker, "9999")
        holding.reject(self.checker)
        self.assertEqual(Holding.objects.get(pk=holding.pk).current_value, Decimal("1000"))


@override_settings(MIHL_BACKGROUND_REPORTS=False)
class SnapshotAndReportTests(TestCase):
    def setUp(self):
        self.board = person("bd@example.com", "Board")
        self.inv = person("inv@example.com")
        Holding.objects.create(investor=self.inv, name="Farm", asset_class="agriculture",
                               amount_invested=Decimal("1000"), current_value=Decimal("1500"))

    def test_snapshot_is_frozen_and_cannot_change_or_vanish(self):
        snap, created = freeze_snapshot()
        self.assertTrue(created)
        self.assertEqual(snapshot_figures(snap)["value"], Decimal("1500"))
        again, created = freeze_snapshot()
        self.assertEqual((again.pk, created), (snap.pk, False))
        snap.data = "{}"
        with self.assertRaises(LedgerLocked):
            snap.save()
        with self.assertRaises(LedgerLocked):
            snap.delete()

    def test_changes_are_measured_against_the_last_snapshot(self):
        FinanceSnapshot.objects.create(period_end=date.today() - timedelta(days=30), data=__import__("json").dumps({
            "invested": "1000", "value": "1000", "gain": "0", "committed": "0", "confirmed": "0", "pending": "0",
            "outstanding": "0", "investors": 1, "by_class": []}))
        data = board_finance()
        self.assertEqual(data["d_value"]["amount"], Decimal("500"))
        self.assertEqual(data["d_value"]["dir"], "up")
        self.assertEqual(data["trend_source"], "frozen")

    def test_background_jobs_freeze_and_make_a_pdf(self):
        freeze = jobs.enqueue(ReportJob.Kind.FREEZE, self.board)
        pdf = jobs.enqueue(ReportJob.Kind.BOARD_PDF, self.board)
        self.assertEqual(jobs.run_pending(), 2)
        freeze.refresh_from_db(); pdf.refresh_from_db()
        self.assertEqual((freeze.status, pdf.status), ("done", "done"))
        self.assertTrue(FinanceSnapshot.objects.exists())
        self.assertTrue(pdf.file.open("rb").read().startswith(b"%PDF"))
        self.assertFalse(jobs.run(pdf.pk))  # already done, so it is not run twice

    def test_a_failing_job_is_recorded_not_raised(self):
        job = jobs.enqueue(ReportJob.Kind.BOARD_PDF, self.board)
        from unittest import mock
        with mock.patch("reports.jobs.build_board_pdf", side_effect=RuntimeError("boom")):
            jobs.run(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertIn("boom", job.error)

    def test_only_the_board_can_request_and_download(self):
        other = person("x@example.com", "Reviewers")
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("board_report_request"), {"kind": "freeze"}).status_code, 403)
        self.client.force_login(self.board)
        self.assertRedirects(self.client.post(reverse("board_report_request"), {"kind": "board_pdf"}), reverse("board_overview"))
        job = ReportJob.objects.get()
        jobs.run(job.pk)
        response = self.client.get(reverse("board_report_download", args=[job.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post(reverse("board_report_request"), {"kind": "nope"}).status_code, 404)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("board_report_download", args=[job.pk])).status_code, 403)

    def test_finance_page_shows_gain_and_controls(self):
        self.client.force_login(self.board)
        response = self.client.get(reverse("board_overview"))
        self.assertContains(response, "+K500")
        self.assertContains(response, "Freeze today")


class FinanceGroupTests(TestCase):
    def test_maker_and_checker_groups_hold_different_permissions(self):
        from .roles import CHECKERS, MAKERS, ensure_finance_groups
        ensure_finance_groups()
        makers = set(Group.objects.get(name=MAKERS).permissions.values_list("codename", flat=True))
        checkers = set(Group.objects.get(name=CHECKERS).permissions.values_list("codename", flat=True))
        self.assertIn("submit_deposit", makers)
        self.assertNotIn("approve_deposit", makers)
        self.assertIn("approve_deposit", checkers)
        self.assertNotIn("submit_deposit", checkers)


class ExpenseTests(TestCase):
    def setUp(self):
        from .roles import ensure_expense_categories
        ensure_expense_categories()
        self.cat = ExpenseCategory.objects.get(name="Travel and accommodation")
        self.maker, self.checker = person("maker@example.com"), person("checker@example.com")
        self.board = person("bd@example.com", "Board")

    def expense(self, amount="500", spent_on=None, **kw):
        return Expense.objects.create(spent_on=spent_on or date.today(), category=self.cat, description="Flights", supplier="Air Niugini",
                                      amount=Decimal(amount), created_by=self.maker, **kw)

    def test_default_categories_exist(self):
        self.assertGreaterEqual(ExpenseCategory.objects.count(), 9)

    def test_needs_a_different_approver_and_then_locks(self):
        e = self.expense()
        with self.assertRaises(ApprovalError):
            e.approve(self.maker)
        e.approve(self.checker)
        e.refresh_from_db()
        self.assertEqual((e.status, e.approved_by), ("approved", self.checker))
        e.amount = Decimal("1")
        with self.assertRaises(LedgerLocked):
            e.save()
        with self.assertRaises(LedgerLocked):
            e.delete()
        with self.assertRaises(LedgerLocked):
            Expense.objects.all().delete()

    def test_zero_or_negative_expense_refused_unless_reversal(self):
        with self.assertRaises(LedgerLocked):
            self.expense("-10")

    def test_reversal_cancels_the_original(self):
        from reports.finance import spend_figures
        e = self.expense("500")
        e.approve(self.checker)
        reversal = Expense.objects.get(pk=e.pk).make_reversal(self.maker)
        self.assertEqual(reversal.amount, Decimal("-500"))
        with self.assertRaises(ApprovalError):
            Expense.objects.get(pk=e.pk).make_reversal(self.maker)
        self.assertEqual(spend_figures()["all"], Decimal("500"))  # the reversal is not approved yet
        reversal.approve(self.checker)
        self.assertEqual(spend_figures()["all"], Decimal("0"))

    def test_only_approved_expenses_count_and_months_are_separated(self):
        from reports.finance import spend_figures
        today = date.today()
        last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=15)
        a, b, c = self.expense("100"), self.expense("40", spent_on=last_month), self.expense("999")
        a.approve(self.checker); b.approve(self.checker)  # c stays pending
        figures = spend_figures()
        self.assertEqual((figures["month"], figures["last_month"], figures["all"]), (Decimal("100"), Decimal("40"), Decimal("140")))
        self.assertEqual(figures["by_category"][0][0], "Travel and accommodation")

    def test_spending_up_is_shown_as_bad(self):
        from reports.finance import _spend_delta
        change = _spend_delta(Decimal("200"), Decimal("100"))
        self.assertEqual((change["dir"], change["tone"]), ("up", "down"))

    def test_board_page_list_filters_and_downloads(self):
        e = self.expense("250")
        e.approve(self.checker)
        self.client.force_login(self.board)
        self.assertContains(self.client.get(reverse("board_overview")), "Money out")
        page = self.client.get(reverse("expenses_list"))
        self.assertContains(page, "Flights")
        self.assertContains(self.client.get(reverse("expenses_list"), {"month": "1999-01"}), "No expenses match")
        csv = self.client.get(reverse("expenses_list"), {"download": "csv"})
        self.assertEqual(csv.status_code, 200)
        self.assertIn("Flights", csv.content.decode("utf-8-sig"))
        self.assertTrue(self.client.get(reverse("expenses_list"), {"download": "pdf"}).content.startswith(b"%PDF"))

    def test_only_the_board_sees_expenses(self):
        self.client.force_login(person("rev@example.com", "Reviewers"))
        self.assertEqual(self.client.get(reverse("expenses_list")).status_code, 403)

    def test_snapshot_keeps_expense_totals(self):
        e = self.expense("300")
        e.approve(self.checker)
        snap, _ = freeze_snapshot()
        self.assertEqual(snapshot_figures(snap)["expenses_total"], Decimal("300"))
