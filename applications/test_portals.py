import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group, Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditLog, REVIEW_GROUP, User
from careers.models import Department, JobApplication, StageChange, Vacancy
from investors.models import CapitalCall, Commitment, Deposit, Holding, VaultDocument
from investors.services import commitment_summary

from .models import Application, Document

MEDIA = tempfile.mkdtemp()
PDF = b"%PDF-1.4\n%secret statement\n"


def pdf(name="a.pdf"):
    return SimpleUploadedFile(name, PDF, content_type="application/pdf")


def make_user(email, **extra):
    return User.objects.create_user(email, "pass-12345", first_name=email.split("@")[0], **extra)


def make_application(user, kind, status="approved", phone="70001234"):
    return Application.objects.create(
        applicant=user, application_type=kind, status=status, full_name=user.first_name.title(),
        phone=phone, date_of_birth=date(1990, 1, 1), address="Section 5, Lae", province="morobe",
    )


@override_settings(MEDIA_ROOT=MEDIA)
class EncryptionTests(TestCase):
    def test_pii_and_files_are_encrypted_at_rest(self):
        user = make_user("ann@example.com")
        app = make_application(user, "job")
        doc = Document.objects.create(application=app, doc_type="cv", file=pdf("cv.pdf"), original_name="cv.pdf")

        with connection.cursor() as cursor:
            cursor.execute("SELECT phone, date_of_birth, address FROM applications_application WHERE id = %s", [app.pk])
            raw = cursor.fetchone()
        for value, plain in zip(raw, ["70001234", "1990-01-01", "Section 5, Lae"]):
            self.assertNotIn(plain, value)
            self.assertTrue(value.startswith("gAAAA"))

        fresh = Application.objects.get(pk=app.pk)
        self.assertEqual(fresh.phone, "70001234")
        self.assertEqual(fresh.date_of_birth, date(1990, 1, 1))

        with open(doc.file.path, "rb") as stored:
            self.assertFalse(stored.read().startswith(b"%PDF"))
        self.assertEqual(doc.file.open("rb").read(), PDF)

    def test_money_is_encrypted_and_summed_in_python(self):
        user = make_user("inv@example.com")
        holding = Holding.objects.create(investor=user, name="Agri", asset_class="agriculture",
                                         amount_invested=Decimal("1000.50"), current_value=Decimal("1200"))
        with connection.cursor() as cursor:
            cursor.execute("SELECT amount_invested FROM investors_holding WHERE id = %s", [holding.pk])
            self.assertTrue(cursor.fetchone()[0].startswith("gAAAA"))
        self.assertEqual(Holding.objects.get(pk=holding.pk).amount_invested, Decimal("1000.50"))


@override_settings(MEDIA_ROOT=MEDIA)
class InvestorPortalTests(TestCase):
    def setUp(self):
        self.investor = make_user("investor@example.com")
        make_application(self.investor, "investor")
        self.other = make_user("other@example.com")
        make_application(self.other, "investor")
        Holding.objects.create(investor=self.investor, name="Agri", asset_class="agriculture",
                               amount_invested=Decimal("1000"), current_value=Decimal("1500"))
        Holding.objects.create(investor=self.investor, name="Estates", asset_class="property",
                               amount_invested=Decimal("500"), current_value=Decimal("500"))

    def test_unapproved_users_are_sent_home(self):
        newcomer = make_user("new@example.com")
        self.client.force_login(newcomer)
        self.assertRedirects(self.client.get(reverse("investor_dashboard")), reverse("dashboard"))

    def test_dashboard_totals_and_allocation(self):
        self.client.force_login(self.investor)
        response = self.client.get(reverse("investor_dashboard"))
        self.assertEqual(response.status_code, 200)
        summary = response.context["s"]
        self.assertEqual(summary["invested"], Decimal("1500"))
        self.assertEqual(summary["value"], Decimal("2000"))
        self.assertEqual([a["pct"] for a in summary["allocation"]], [Decimal("75.0"), Decimal("25.0")])

    def test_vault_documents_are_private_but_shared_ones_are_visible(self):
        mine = VaultDocument.objects.create(investor=self.investor, category="statement", title="Mine",
                                            document_date=date(2026, 9, 30), file=pdf())
        shared = VaultDocument.objects.create(investor=None, category="annual_report", title="Annual",
                                              document_date=date(2026, 6, 30), file=pdf())
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("vault_download", args=[mine.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("vault_download", args=[shared.pk])).status_code, 200)
        self.client.force_login(self.investor)
        response = self.client.get(reverse("vault_download", args=[mine.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), PDF)
        self.assertTrue(AuditLog.objects.filter(action="vault_download", user=self.investor).exists())

    def test_deposits_count_only_when_confirmed(self):
        commitment = Commitment.objects.create(investor=self.investor, title="Fund I", committed_amount=Decimal("10000"))
        call = CapitalCall.objects.create(commitment=commitment, amount=Decimal("4000"), due_date=date.today() + timedelta(days=10))
        self.client.force_login(self.investor)
        response = self.client.post(reverse("capital"), {
            "commitment": commitment.pk, "call": call.pk, "amount": "4000.00", "bank_reference": "REF-1",
        })
        self.assertRedirects(response, reverse("capital"))
        deposit = Deposit.objects.get()
        self.assertEqual(deposit.status, Deposit.Status.PENDING)
        self.assertEqual(commitment_summary(self.investor)["total_outstanding"], Decimal("10000"))

        Deposit.objects.filter(pk=deposit.pk).update(status=Deposit.Status.CONFIRMED, confirmed_at=timezone.now())
        summary = commitment_summary(self.investor)
        self.assertEqual(summary["total_outstanding"], Decimal("6000"))
        self.assertEqual(summary["rows"][0]["calls"][0]["state"], "Paid")

    def test_cannot_deposit_against_someone_elses_commitment(self):
        theirs = Commitment.objects.create(investor=self.other, title="Theirs", committed_amount=Decimal("500"))
        self.client.force_login(self.investor)
        self.client.post(reverse("capital"), {"commitment": theirs.pk, "amount": "10", "bank_reference": "X"})
        self.assertFalse(Deposit.objects.exists())


@override_settings(MEDIA_ROOT=MEDIA)
class CareersTests(TestCase):
    def setUp(self):
        self.member = make_user("member@example.com")
        self.profile = make_application(self.member, "job")
        Document.objects.create(application=self.profile, doc_type="cv", file=pdf("cv.pdf"), original_name="cv.pdf")
        Document.objects.create(application=self.profile, doc_type="cover_letter", file=pdf("cl.pdf"), original_name="cl.pdf")
        dept = Department.objects.create(name="Finance")
        self.open = Vacancy.objects.create(title="Accountant", department=dept, location="Lae", level="mid",
                                           description="Keep the books.", status="open")
        Vacancy.objects.create(title="Hidden", department=dept, location="Lae", level="mid", description="x", status="draft")
        Vacancy.objects.create(title="Expired", department=dept, location="Lae", level="mid", description="x",
                               status="open", closes_on=date.today() - timedelta(days=1))

    def test_job_board_shows_only_open_vacancies_and_filters(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("job_board"))
        self.assertEqual([v.title for v in response.context["vacancies"]], ["Accountant"])
        response = self.client.get(reverse("job_board"), {"level": "senior"})
        self.assertEqual(len(response.context["vacancies"]), 0)

    def test_unapproved_member_cannot_use_job_board(self):
        newcomer = make_user("new@example.com")
        make_application(newcomer, "job", status="submitted")
        self.client.force_login(newcomer)
        self.assertRedirects(self.client.get(reverse("job_board")), reverse("dashboard"))

    def test_apply_once_and_cv_required(self):
        self.client.force_login(self.member)
        url = reverse("vacancy_detail", args=[self.open.pk])
        self.client.post(url, {"cover_note": "Hello"})
        self.client.post(url, {"cover_note": "Again"})
        self.assertEqual(JobApplication.objects.count(), 1)

        no_cv = make_user("nocv@example.com")
        make_application(no_cv, "job")
        self.client.force_login(no_cv)
        self.client.post(url, {"cover_note": "Hi"})
        self.assertEqual(JobApplication.objects.count(), 1)

    def hiring_user(self):
        user = make_user("hr@example.com")
        user.groups.add(Group.objects.get_or_create(name="Recruiters")[0])
        return user

    def test_only_hiring_staff_reach_the_ats(self):
        job = JobApplication.objects.create(vacancy=self.open, member=self.profile)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("ats_pipeline")).status_code, 403)
        self.assertEqual(self.client.get(reverse("ats_detail", args=[job.pk])).status_code, 403)

        self.client.force_login(self.hiring_user())
        self.assertEqual(self.client.get(reverse("ats_pipeline")).status_code, 200)
        self.assertEqual(self.client.get(reverse("ats_detail", args=[job.pk])).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="ats_view_candidate").exists())

    def test_score_note_and_stage_move(self):
        job = JobApplication.objects.create(vacancy=self.open, member=self.profile)
        self.client.force_login(self.hiring_user())
        url = reverse("ats_detail", args=[job.pk])
        self.client.post(url, {"action": "score", "score-skills": 4, "score-experience": 3, "score-education": 5, "score-comment": "Good"})
        self.client.post(url, {"action": "note", "note-body": "Call on Monday"})
        self.client.post(url, {"action": "stage", "stage-stage": "interview"})
        job.refresh_from_db()
        self.assertEqual(job.stage, "interview")
        self.assertEqual(job.average_score(), 12.0)
        self.assertEqual(job.notes.count(), 1)
        self.assertEqual(StageChange.objects.get().to_stage, "interview")

    def test_hiring_staff_can_open_candidate_documents_but_not_investor_documents(self):
        JobApplication.objects.create(vacancy=self.open, member=self.profile)
        investor = make_user("inv@example.com")
        inv_app = make_application(investor, "investor")
        inv_doc = Document.objects.create(application=inv_app, doc_type="id", file=pdf("id.pdf"), original_name="id.pdf")
        cv = self.profile.documents.get(doc_type="cv")

        self.client.force_login(self.hiring_user())
        self.assertEqual(self.client.get(reverse("document_download", args=[cv.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("document_download", args=[inv_doc.pk])).status_code, 403)
