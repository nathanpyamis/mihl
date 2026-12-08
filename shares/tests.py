from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import AuditLog, User

from .models import ShareApplication


def person(email, *groups):
    user = User.objects.create_user(email, "pass-12345", first_name=email.split("@")[0], last_name="Test")
    for name in groups:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    return user


def personal_post(**extra):
    data = {
        "full_name": "Nathan Yamis", "gender": "male", "occupation": "Developer", "residential_address": "Section 5, Lae",
        "father_village": "Busu, Ward 3, Lae Rural, Lae", "mother_village": "Salamaua, Ward 1, Huon Gulf",
        "phone": "70000000", "postal_address": "PO Box 1, Lae", "email": "n@example.com",
        "number_of_shares": "1000", "total_value": "10000.00", "payment_date": (date.today() + timedelta(days=7)).isoformat(),
    }
    data.update(extra)
    return data


def group_post(**extra):
    data = {
        "business_name": "Kwilah Ltd", "nature_of_business": "Consulting", "ipa_number": "1-12345",
        "street_address": "Top Town, Lae", "contact_person": "Mary Kila", "phone": "70001111",
        "postal_address": "PO Box 2, Lae", "email": "info@kwilah.example", "number_of_shares": "500",
        "total_value": "5000", "payment_date": (date.today() + timedelta(days=3)).isoformat(),
    }
    data.update(extra)
    return data


class ShareApplicationTests(TestCase):
    def setUp(self):
        self.buyer = person("buyer@example.com")
        self.client.force_login(self.buyer)

    def test_personal_application_is_saved_and_encrypted(self):
        response = self.client.post(reverse("share_apply", args=["personal"]), personal_post())
        share = ShareApplication.objects.get()
        self.assertRedirects(response, reverse("share_detail", args=[share.pk]))
        self.assertEqual((share.kind, share.status, share.applicant), ("personal", "submitted", self.buyer))
        self.assertEqual(share.total_value, Decimal("10000.00"))
        with connection.cursor() as cursor:
            cursor.execute("SELECT phone, residential_address, total_value FROM shares_shareapplication")
            for raw in cursor.fetchone():
                self.assertTrue(raw.startswith("gAAAA"))
        self.assertTrue(share.reference.startswith("SH-"))

    def test_group_application(self):
        self.client.post(reverse("share_apply", args=["group"]), group_post())
        share = ShareApplication.objects.get()
        self.assertEqual((share.kind, share.display_name, share.ipa_number), ("group", "Kwilah Ltd", "1-12345"))

    def test_required_fields_and_numbers(self):
        for bad in (personal_post(full_name=""), personal_post(number_of_shares="0"), personal_post(total_value="0"),
                    personal_post(payment_date=(date.today() - timedelta(days=1)).isoformat()), personal_post(gender="")):
            self.assertEqual(self.client.post(reverse("share_apply", args=["personal"]), bad).status_code, 200)
        self.assertFalse(ShareApplication.objects.exists())
        self.assertEqual(self.client.post(reverse("share_apply", args=["group"]), group_post(ipa_number="")).status_code, 200)
        self.assertFalse(ShareApplication.objects.exists())

    @override_settings(MIHL_SHARE_PRICE="10")
    def test_total_must_match_share_price_when_one_is_set(self):
        self.assertEqual(self.client.post(reverse("share_apply", args=["personal"]), personal_post(total_value="9999")).status_code, 200)
        self.assertFalse(ShareApplication.objects.exists())
        self.client.post(reverse("share_apply", args=["personal"]), personal_post(total_value="10000"))
        self.assertEqual(ShareApplication.objects.count(), 1)

    def test_unknown_kind_is_404(self):
        self.assertEqual(self.client.get(reverse("share_apply", args=["bogus"])).status_code, 404)

    def test_applicant_can_edit_only_while_waiting(self):
        self.client.post(reverse("share_apply", args=["personal"]), personal_post())
        share = ShareApplication.objects.get()
        self.client.post(reverse("share_edit", args=[share.pk]), personal_post(number_of_shares="2000", total_value="20000"))
        share.refresh_from_db()
        self.assertEqual(share.number_of_shares, 2000)
        share.status = "approved"
        share.save()
        self.client.post(reverse("share_edit", args=[share.pk]), personal_post(number_of_shares="3000", total_value="30000"))
        share.refresh_from_db()
        self.assertEqual(share.number_of_shares, 2000)

    def test_only_the_owner_reviewers_and_board_can_open_an_application(self):
        self.client.post(reverse("share_apply", args=["personal"]), personal_post())
        share = ShareApplication.objects.get()
        for user, code in ((person("other@example.com"), 403), (person("rec@example.com", "Recruiters"), 403),
                           (person("rev@example.com", "Reviewers"), 200), (person("bd@example.com", "Board"), 200), (self.buyer, 200)):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("share_detail", args=[share.pk])).status_code, code, user.email)
            self.assertEqual(self.client.get(reverse("share_pdf", args=[share.pk])).status_code, code, user.email)


class BoardDecisionTests(TestCase):
    def setUp(self):
        self.buyer = person("buyer@example.com")
        self.share = ShareApplication.objects.create(
            applicant=self.buyer, kind="personal", full_name="Buyer", gender="female", phone="7000", postal_address="PO",
            email="buyer@example.com", number_of_shares=100, total_value=Decimal("1000"), payment_date=date.today(),
        )
        self.board = person("bd@example.com", "Board")
        self.url = reverse("share_decide", args=[self.share.pk])

    def test_board_approves_then_marks_payment(self):
        self.client.force_login(self.board)
        self.client.post(self.url, {"decision": "approve", "note": "Collect bank details at the office."})
        self.share.refresh_from_db()
        self.assertEqual((self.share.status, self.share.decided_by), ("approved", self.board))
        self.assertTrue(AuditLog.objects.filter(action="share_application_decided").exists())
        self.client.post(self.url, {"action": "payment"})
        self.share.refresh_from_db()
        self.assertEqual(self.share.status, "completed")
        self.assertIsNotNone(self.share.payment_confirmed_at)

    def test_disapproval_needs_a_reason_and_cannot_be_redecided(self):
        self.client.force_login(self.board)
        self.assertEqual(self.client.post(self.url, {"decision": "disapprove", "note": ""}).status_code, 200)
        self.share.refresh_from_db()
        self.assertEqual(self.share.status, "submitted")
        self.client.post(self.url, {"decision": "disapprove", "note": "Not eligible."})
        self.client.post(self.url, {"decision": "approve"})
        self.share.refresh_from_db()
        self.assertEqual(self.share.status, "disapproved")

    def test_payment_needs_approval_first(self):
        self.client.force_login(self.board)
        self.client.post(self.url, {"action": "payment"})
        self.share.refresh_from_db()
        self.assertEqual(self.share.status, "submitted")

    def test_nobody_else_can_decide(self):
        for user in (self.buyer, person("rev@example.com", "Reviewers"), person("rec@example.com", "Recruiters")):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url, {"decision": "approve"}).status_code, 403, user.email)
        self.share.refresh_from_db()
        self.assertEqual(self.share.status, "submitted")

    def test_pdf_form_downloads_for_the_applicant(self):
        self.client.force_login(self.buyer)
        response = self.client.get(reverse("share_pdf", args=[self.share.pk]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_register_filters_downloads_and_access(self):
        self.client.force_login(self.board)
        page = self.client.get(reverse("share_register"), {"status": "submitted"})
        self.assertEqual(len(page.context["applications"]), 1)
        self.assertEqual(len(self.client.get(reverse("share_register"), {"status": "approved"}).context["applications"]), 0)
        csv = self.client.get(reverse("share_register"), {"download": "csv"}).content.decode()
        self.assertIn("buyer@example.com", csv)
        self.assertEqual(self.client.get(reverse("share_register"), {"download": "pdf"})["Content-Type"], "application/pdf")
        self.assertTrue(AuditLog.objects.filter(action="share_register_download").exists())
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("share_register")).status_code, 403)

    def test_board_overview_counts_shares(self):
        self.share.status, self.share.decided_by = "approved", self.board
        self.share.save()
        self.client.force_login(self.board)
        shares = self.client.get(reverse("board_overview")).context["shares"]
        self.assertEqual((shares["approved"], shares["shares_committed"], shares["value_committed"]), (1, 100, Decimal("1000")))
