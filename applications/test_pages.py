import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import REVIEW_GROUP
from investors.models import Holding, PortfolioSnapshot

from .test_portals import make_application, make_user

MEDIA = tempfile.mkdtemp()


class PublicPageTests(TestCase):
    def test_public_pages_open_without_login(self):
        expected = {
            "home": "Our business activities",
            "about": "Mining Partnerships",
            "services": "Wealth Management",
            "investment": "Membership Required",
        }
        for name, text in expected.items():
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200, name)
            self.assertContains(response, text)
            self.assertContains(response, "info@morobeinvestment.com.pg")  # shared footer

    def test_signed_in_investor_is_offered_the_portal(self):
        user = make_user("inv@example.com")
        make_application(user, "investor")
        self.client.force_login(user)
        response = self.client.get(reverse("investment"))
        self.assertContains(response, "Open investor portal")
        self.assertNotContains(response, "Membership Required")

    def test_signed_in_user_without_application_can_start_one(self):
        self.client.force_login(make_user("new@example.com"))
        response = self.client.get(reverse("investment"))
        self.assertContains(response, reverse("apply", args=["investor"]))
        self.assertContains(response, reverse("apply", args=["job"]))


class KinaFilterTests(TestCase):
    def render(self, value, places=2):
        return Template("{% load money %}{{ v|kina:p }}").render(Context({"v": value, "p": places}))

    def test_formats_positive_and_negative_amounts(self):
        self.assertEqual(self.render(Decimal("1234.5")), "K1,234.50")
        self.assertEqual(self.render(Decimal("-8000")), "-K8,000.00")
        self.assertEqual(self.render(Decimal("987000"), 0), "K987,000")


@override_settings(MEDIA_ROOT=MEDIA)
class DashboardTests(TestCase):
    def test_new_member_sees_onboarding_and_limited_menu(self):
        self.client.force_login(make_user("new@example.com"))
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Start your application")
        self.assertNotContains(response, "Document vault")

    def test_investor_dashboard_shows_totals_chart_and_menu(self):
        user = make_user("inv@example.com")
        make_application(user, "investor")
        Holding.objects.create(investor=user, name="Hydro", asset_class="energy",
                               amount_invested=Decimal("1000"), current_value=Decimal("1500"))
        for i, value in enumerate(("1000", "1200", "1500")):
            PortfolioSnapshot.objects.create(investor=user, as_of=date.today() - timedelta(days=30 * (2 - i)), total_value=Decimal(value))
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "K1,000.00")  # total capital invested
        self.assertContains(response, "K1,500.00")  # current value
        self.assertContains(response, "<rect")  # bar chart
        self.assertContains(response, "Document vault")
        self.assertEqual(len(response.context["investor"]["chart"]["bars"]), 3)
        short = self.client.get(reverse("dashboard"), {"range": "6m"})
        self.assertEqual(short.status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard"), {"range": "nonsense"}).status_code, 200)

    def test_member_dashboard_shows_job_menu(self):
        user = make_user("mem@example.com")
        make_application(user, "job")
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Open vacancies")
        self.assertContains(response, "Job board")
        self.assertNotContains(response, "Document vault")

    def test_reviewer_dashboard_lists_the_queue(self):
        applicant = make_user("a@example.com")
        make_application(applicant, "investor", status="submitted")
        reviewer = make_user("rev@example.com")
        reviewer.groups.add(Group.objects.get_or_create(name=REVIEW_GROUP)[0])
        self.client.force_login(reviewer)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Awaiting review")
        self.assertContains(response, "Next in the review queue")
        self.assertEqual(response.context["reviewer"]["waiting"], 1)

    def test_logged_in_pages_use_the_app_shell(self):
        user = make_user("inv@example.com")
        make_application(user, "investor")
        self.client.force_login(user)
        for name in ("investor_dashboard", "vault", "capital", "news"):
            self.assertContains(self.client.get(reverse(name)), 'class="side"')


@override_settings(MEDIA_ROOT=MEDIA)
class PaginatedPageTests(TestCase):
    """The app shell must not overwrite context names the views use (it once shadowed `page`)."""

    def test_review_queue_lists_applications_with_working_links(self):
        applicant = make_user("a@example.com")
        application = make_application(applicant, "investor", status="submitted")
        reviewer = make_user("rev@example.com")
        reviewer.groups.add(Group.objects.get_or_create(name=REVIEW_GROUP)[0])
        self.client.force_login(reviewer)
        response = self.client.get(reverse("review_queue"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("review_detail", args=[application.pk]))

    def test_investor_news_lists_published_posts(self):
        from django.utils import timezone

        from investors.models import NewsPost

        user = make_user("inv@example.com")
        make_application(user, "investor")
        NewsPost.objects.create(title="Quarterly letter", body="Text", is_published=True, published_at=timezone.now())
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse("news")), "Quarterly letter")
