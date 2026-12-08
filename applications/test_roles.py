import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditLog, User
from careers.models import Department, JobApplication, Vacancy
from investors.models import Holding, NewsPost
from reports import exports

from .models import Application, Category, Document

MEDIA = tempfile.mkdtemp()
PDF = b"%PDF-1.4\n%test\n"


def pdf(name="a.pdf"):
    return SimpleUploadedFile(name, PDF, content_type="application/pdf")


def user_in(email, *groups, **extra):
    extra.setdefault("first_name", email.split("@")[0])
    user = User.objects.create_user(email, "pass-12345", **extra)
    for name in groups:
        user.groups.add(Group.objects.get_or_create(name=name)[0])
    return user


def application(user, kind, status="approved", categories=(), **extra):
    app = Application.objects.create(
        applicant=user, application_type=kind, status=status, full_name=user.first_name.title(),
        phone="70001234", date_of_birth=date(1990, 1, 1), address="Lae", province="morobe", **extra,
    )
    app.categories.set(Category.objects.filter(slug__in=categories))
    return app


def docs_post(prefix_types):
    data = {"docs-TOTAL_FORMS": str(len(prefix_types)), "docs-INITIAL_FORMS": "0",
            "docs-MIN_NUM_FORMS": "0", "docs-MAX_NUM_FORMS": "10"}
    for i, doc_type in enumerate(prefix_types):
        data[f"docs-{i}-doc_type"] = doc_type
        data[f"docs-{i}-file"] = pdf(f"{doc_type}.pdf")
    return data


def investor_post(types, investor_type="individual", **extra):
    data = {
        "full_name": "Inv Estor", "phone": "70000000", "date_of_birth": "1980-01-01", "address": "Lae",
        "province": "morobe", "investor_type": investor_type, "organisation_name": "",
        "investment_range": "100k_500k", "source_of_funds": "Savings",
        "categories": [Category.objects.get(slug="agriculture").pk],
    }
    data.update(docs_post(types))
    data.update(extra)
    return data


class ExportHelperTests(SimpleTestCase):
    def test_csv_neutralises_formulas_and_has_bom(self):
        text = exports.build_csv(["Name"], [["=cmd()"], ["+1"], ["-2"], ["@x"], ["Normal"]])
        self.assertTrue(text.startswith("﻿"))
        for bad in ("=cmd()", "+1", "-2", "@x"):
            self.assertIn("'" + bad, text)
        self.assertIn("Normal", text)

    def test_pdf_is_a_pdf_even_with_markup_in_cells(self):
        data = exports.build_pdf("Title", "Sub", ["A", "B"], [["<b>&</b>", "x"]] * 3)
        self.assertTrue(data.startswith(b"%PDF"))


class RoleTests(TestCase):
    def test_groups_and_categories_are_seeded_by_migrate(self):
        for name in ("Reviewers", "Recruiters", "Board"):
            self.assertTrue(Group.objects.filter(name=name).exists(), name)
        self.assertEqual(Category.objects.count(), 12)

    def test_group_membership_gives_roles_and_ignores_case(self):
        self.assertTrue(user_in("a@example.com", "reviewers").is_reviewer)
        self.assertTrue(user_in("b@example.com", "Recruiters").is_recruiter)
        self.assertTrue(user_in("c@example.com", "BOARD").is_board)
        plain = user_in("d@example.com")
        self.assertFalse(plain.has_staff_role)
        boss = User.objects.create_superuser("e@example.com", "pass-12345")
        self.assertTrue(boss.is_reviewer and boss.is_recruiter and boss.is_board)

    def test_inactive_user_has_no_role(self):
        user = user_in("x@example.com", "Board")
        user.is_active = False
        self.assertFalse(user.is_board)

    def test_setup_roles_renames_the_old_group_and_keeps_members(self):
        Group.objects.filter(name="Reviewers").delete()
        old = Group.objects.create(name="Review Committee")
        member = user_in("m@example.com")
        member.groups.add(old)
        call_command("setup_roles", stdout=open("/dev/null", "w"))
        self.assertTrue(User.objects.get(pk=member.pk).is_reviewer)
        self.assertFalse(Group.objects.filter(name="Review Committee").exists())


@override_settings(MEDIA_ROOT=MEDIA)
class DocumentRuleTests(TestCase):
    def setUp(self):
        self.person = user_in("person@example.com")
        self.client.force_login(self.person)

    def post_investor(self, *args, **kwargs):
        return self.client.post(reverse("apply", args=["investor"]), investor_post(*args, **kwargs))

    def test_individual_investor_needs_only_proof_of_funds(self):
        self.assertRedirects(self.post_investor(["proof_funds"]), reverse("application_detail"))
        app = Application.objects.get()
        self.assertEqual(list(app.categories.values_list("slug", flat=True)), ["agriculture"])

    def test_company_investor_needs_profile_ipa_and_name_certificate(self):
        response = self.post_investor(["proof_funds", "company_profile"], "company", organisation_name="Acme Ltd")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Application.objects.exists())
        full = ["proof_funds", "company_profile", "ipa_cert", "business_name_cert", "other"]
        self.assertRedirects(self.post_investor(full, "company", organisation_name="Acme Ltd"), reverse("application_detail"))
        self.assertEqual(Application.objects.get().documents.count(), 5)

    def test_investor_cannot_upload_a_resume(self):
        response = self.post_investor(["proof_funds", "cv"])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Application.objects.exists())

    def test_job_applicant_can_only_upload_resume_and_cover_letter(self):
        data = {
            "full_name": "Job Seeker", "phone": "70000000", "date_of_birth": "1995-05-05", "address": "Lae",
            "province": "morobe", "course_category": "Logistics & Warehousing", "position_applied": "Warehousing (Inventory Management and Stock Control)", "highest_qualification": "degree",
            "years_experience": "2", "categories": [Category.objects.first().pk],
        }
        bad = dict(data, **docs_post(["cv", "cover_letter", "proof_funds"]))
        self.assertEqual(self.client.post(reverse("apply", args=["job"]), bad).status_code, 200)
        self.assertFalse(Application.objects.exists())
        good = dict(data, **docs_post(["cv", "cover_letter"]))
        self.assertRedirects(self.client.post(reverse("apply", args=["job"]), good), reverse("application_detail"))

    def test_at_least_one_category_is_required(self):
        response = self.post_investor(["proof_funds"], categories=[])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Application.objects.exists())


@override_settings(MEDIA_ROOT=MEDIA)
class FeedAndOpeningTests(TestCase):
    def setUp(self):
        self.recruiter = user_in("rec@example.com", "Recruiters", first_name="Rita", last_name="Kila")
        self.job_user = user_in("job@example.com")
        self.job_app = application(self.job_user, "job")
        Document.objects.create(application=self.job_app, doc_type="cv", file=pdf(), original_name="cv.pdf")
        Document.objects.create(application=self.job_app, doc_type="cover_letter", file=pdf(), original_name="cl.pdf")
        self.inv_user = user_in("inv@example.com")
        self.inv_app = application(self.inv_user, "investor", investor_type="individual")
        self.dept = Department.objects.create(name="Finance")

    def opening(self, audience, title="Role", **extra):
        return Vacancy.objects.create(
            title=title, department=self.dept, location="Lae", level="mid", description="Work.", status="open",
            audience=audience, posted_by=self.recruiter, closes_on=date.today() + timedelta(days=10), **extra,
        )

    def titles(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse("feed"))
        self.assertEqual(response.status_code, 200)
        return [i["object"].title for i in response.context["page"]]

    def test_recruiter_posts_an_opening_for_investors_only(self):
        self.client.force_login(self.recruiter)
        response = self.client.post(reverse("opening_create"), {
            "title": "Investor liaison", "department": "", "new_department": "Partnerships", "location": "Lae",
            "level": "senior", "employment_type": "full_time", "audience": "investor",
            "closes_on": (date.today() + timedelta(days=5)).isoformat(), "status": "open", "description": "Talk to investors.",
        })
        self.assertRedirects(response, reverse("openings_manage"))
        opening = Vacancy.objects.get(title="Investor liaison")
        self.assertEqual(opening.posted_by, self.recruiter)
        self.assertEqual(opening.audience, "investor")
        self.assertTrue(Department.objects.filter(name="Partnerships").exists())

    def test_non_recruiters_cannot_post_or_manage_openings(self):
        for user in (self.job_user, self.inv_user, user_in("rev@example.com", "Reviewers"), user_in("bd@example.com", "Board")):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("opening_create")).status_code, 403, user.email)
            self.assertEqual(self.client.get(reverse("openings_manage")).status_code, 403, user.email)

    def test_audience_decides_who_sees_an_opening(self):
        self.opening("job", "For jobs")
        self.opening("investor", "For investors")
        self.opening("both", "For both")
        self.assertEqual(sorted(self.titles(self.job_user)), ["For both", "For jobs"])
        self.assertEqual(sorted(self.titles(self.inv_user)), ["For both", "For investors"])
        self.assertEqual(len(self.titles(self.recruiter)), 3)
        self.assertEqual(len(self.titles(user_in("bd@example.com", "Board"))), 3)

    def test_feed_shows_poster_time_and_closing_date(self):
        self.opening("both", "Visible")
        self.client.force_login(self.job_user)
        response = self.client.get(reverse("feed"))
        self.assertContains(response, "Rita Kila")
        self.assertContains(response, "Applications close")
        self.assertContains(response, timezone.localtime(Vacancy.objects.get().created_at).strftime("%H:%M"))

    def test_job_applicant_cannot_open_an_investor_only_opening(self):
        investor_role = self.opening("investor")
        self.client.force_login(self.job_user)
        self.assertEqual(self.client.get(reverse("vacancy_detail", args=[investor_role.pk])).status_code, 404)

    def test_investor_applies_with_an_amount_and_no_cv(self):
        role = self.opening("investor")
        self.client.force_login(self.inv_user)
        self.client.post(reverse("vacancy_detail", args=[role.pk]), {"cover_note": "Interested", "proposed_amount": "250000"})
        job = JobApplication.objects.get()
        self.assertEqual(job.proposed_amount, Decimal("250000"))

    def test_job_applicant_needs_resume_and_cover_letter(self):
        role = self.opening("job")
        other = user_in("other@example.com")
        other_app = application(other, "job")
        Document.objects.create(application=other_app, doc_type="cv", file=pdf(), original_name="cv.pdf")
        self.client.force_login(other)
        self.client.post(reverse("vacancy_detail", args=[role.pk]), {"cover_note": "Hi"})
        self.assertFalse(JobApplication.objects.exists())
        self.client.force_login(self.job_user)
        self.client.post(reverse("vacancy_detail", args=[role.pk]), {"cover_note": "Hi"})
        self.assertEqual(JobApplication.objects.count(), 1)

    def test_news_by_recruiter_and_board_only(self):
        for allowed in (self.recruiter, user_in("bd@example.com", "Board")):
            self.client.force_login(allowed)
            self.assertEqual(self.client.get(reverse("post_news")).status_code, 200)
        for denied in (self.job_user, self.inv_user, user_in("rev@example.com", "Reviewers")):
            self.client.force_login(denied)
            self.assertEqual(self.client.get(reverse("post_news")).status_code, 403, denied.email)
        self.client.force_login(self.recruiter)
        self.client.post(reverse("post_news"), {"kind": "notice", "title": "Office closed", "body": "Friday."})
        post = NewsPost.objects.get()
        self.assertEqual(post.author, self.recruiter)
        self.assertTrue(post.is_published)

    def test_shareholder_news_is_hidden_from_job_applicants(self):
        NewsPost.objects.create(kind="notice", title="Public notice", body="x", is_published=True)
        NewsPost.objects.create(kind="quarterly_letter", title="Investor letter", body="x", is_published=True)
        self.assertEqual(self.titles(self.job_user), ["Public notice"])
        self.assertEqual(sorted(self.titles(self.inv_user)), ["Investor letter", "Public notice"])

    def test_unapproved_people_have_no_feed(self):
        newcomer = user_in("new@example.com")
        application(newcomer, "job", status="submitted")
        self.client.force_login(newcomer)
        self.assertRedirects(self.client.get(reverse("feed")), reverse("dashboard"))


@override_settings(MEDIA_ROOT=MEDIA)
class DirectoryAndExportTests(TestCase):
    def setUp(self):
        self.reviewer = user_in("rev@example.com", "Reviewers")
        self.board = user_in("bd@example.com", "Board")
        self.recruiter = user_in("rec@example.com", "Recruiters")
        self.people = {
            "miner": application(user_in("miner@example.com"), "investor", categories=["mining-partnerships"]),
            "farmer": application(user_in("farmer@example.com"), "job", categories=["agriculture", "forestry-products"]),
            "both": application(user_in("both@example.com"), "investor", categories=["mining-partnerships", "agriculture"]),
            "waiting": application(user_in("waiting@example.com"), "job", status="submitted", categories=["agriculture"]),
        }

    def names(self, user, **params):
        self.client.force_login(user)
        response = self.client.get(reverse("members_directory"), params)
        self.assertEqual(response.status_code, 200)
        return sorted(a.applicant.first_name for a in response.context["page"])

    def test_default_list_is_the_final_list(self):
        self.assertEqual(self.names(self.reviewer), ["both", "farmer", "miner"])

    def test_filter_by_one_or_several_categories(self):
        self.assertEqual(self.names(self.reviewer, category="mining-partnerships"), ["both", "miner"])
        self.assertEqual(
            self.names(self.reviewer, category=["mining-partnerships", "forestry-products"]), ["both", "farmer", "miner"]
        )

    def test_filter_by_type_and_list(self):
        self.assertEqual(self.names(self.board, type="job"), ["farmer"])
        self.assertEqual(self.names(self.board, type="investor", category="agriculture"), ["both"])
        self.assertEqual(self.names(self.board, list="review"), ["waiting"])
        self.assertEqual(len(self.names(self.board, list="all")), 4)

    def test_a_person_in_two_selected_categories_is_listed_once(self):
        self.assertEqual(self.names(self.reviewer, category=["mining-partnerships", "agriculture"]).count("both"), 1)

    def test_csv_download_respects_filters_and_is_logged(self):
        self.client.force_login(self.reviewer)
        response = self.client.get(reverse("members_directory"), {"category": "mining-partnerships", "type": "investor", "download": "csv"})
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        text = response.content.decode("utf-8")
        self.assertTrue(text.startswith("﻿"))
        self.assertIn("miner@example.com", text)
        self.assertNotIn("farmer@example.com", text)
        self.assertTrue(AuditLog.objects.filter(action="member_list_download").exists())

    def test_pdf_download(self):
        self.client.force_login(self.board)
        response = self.client.get(reverse("members_directory"), {"download": "pdf"})
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_only_reviewers_and_board_see_the_directory(self):
        for user in (self.recruiter, self.people["miner"].applicant, user_in("nobody@example.com")):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("members_directory")).status_code, 403, user.email)
            self.assertEqual(self.client.get(reverse("members_directory"), {"download": "csv"}).status_code, 403)

    def test_candidate_export_is_for_recruiters_only(self):
        dept = Department.objects.create(name="Ops")
        role = Vacancy.objects.create(title="Driver", department=dept, location="Lae", level="entry", description="x", status="open")
        JobApplication.objects.create(vacancy=role, member=self.people["farmer"], stage="interview")
        JobApplication.objects.create(vacancy=role, member=self.people["both"], stage="hired")
        self.client.force_login(self.recruiter)
        review = self.client.get(reverse("ats_export"), {"list": "review", "download": "csv"}).content.decode()
        final = self.client.get(reverse("ats_export"), {"list": "final", "download": "csv"}).content.decode()
        self.assertIn("farmer@example.com", review)
        self.assertNotIn("both@example.com", review)
        self.assertIn("both@example.com", final)
        self.assertNotIn("farmer@example.com", final)
        self.assertEqual(self.client.get(reverse("ats_export")).status_code, 200)
        for user in (self.reviewer, self.board):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("ats_export")).status_code, 403)

    def test_recruiters_do_not_see_investor_papers_or_personal_details(self):
        dept = Department.objects.create(name="Ops")
        role = Vacancy.objects.create(title="Liaison", department=dept, location="Lae", level="mid", description="x",
                                      status="open", audience="investor")
        investor_app = self.people["miner"]
        proof = Document.objects.create(application=investor_app, doc_type="proof_funds", file=pdf(), original_name="bank.pdf")
        job = JobApplication.objects.create(vacancy=role, member=investor_app)
        self.client.force_login(self.recruiter)
        page = self.client.get(reverse("ats_detail", args=[job.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "bank.pdf")
        self.assertNotContains(page, "70001234")  # phone
        self.assertEqual(self.client.get(reverse("document_download", args=[proof.pk])).status_code, 403)
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.get(reverse("document_download", args=[proof.pk])).status_code, 200)


@override_settings(MEDIA_ROOT=MEDIA)
class BoardTests(TestCase):
    def test_board_overview_adds_up_members_and_money(self):
        board = user_in("bd@example.com", "Board")
        inv = user_in("inv@example.com")
        application(inv, "investor", categories=["agriculture"])
        application(user_in("job@example.com"), "job", status="submitted", categories=["agriculture"])
        Holding.objects.create(investor=inv, name="Farm", asset_class="agriculture",
                               amount_invested=Decimal("1000"), current_value=Decimal("1500"))
        self.client.force_login(board)
        response = self.client.get(reverse("board_overview"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["members"]["total"], 2)
        self.assertEqual(response.context["members"]["waiting"], 1)
        self.assertEqual(response.context["finance"]["gain"], Decimal("500"))
        row = next(c for c in response.context["per_category"] if c["name"] == "Agriculture")
        self.assertEqual((row["investors"], row["job"], row["waiting"]), (1, 0, 1))

    def test_only_the_board_sees_it(self):
        for user in (user_in("rev@example.com", "Reviewers"), user_in("rec@example.com", "Recruiters"), user_in("x@example.com")):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("board_overview")).status_code, 403, user.email)

    def test_menus_differ_by_account_and_role(self):
        job = user_in("job@example.com")
        application(job, "job")
        inv = user_in("inv@example.com")
        application(inv, "investor")
        self.client.force_login(job)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, reverse("job_board"))
        self.assertNotContains(page, reverse("vault"))
        self.client.force_login(inv)
        page = self.client.get(reverse("dashboard"))
        self.assertContains(page, reverse("vault"))
        self.assertNotContains(page, reverse("member_profile"))
        for group, shown, hidden in (
            ("Reviewers", "review_queue", "openings_manage"),
            ("Recruiters", "openings_manage", "board_overview"),
            ("Board", "board_overview", "openings_manage"),
        ):
            self.client.force_login(user_in(f"{group}@example.com", group))
            page = self.client.get(reverse("dashboard"))
            self.assertContains(page, reverse(shown))
            self.assertNotContains(page, reverse(hidden))
            self.assertNotContains(page, reverse("choose_type"))
