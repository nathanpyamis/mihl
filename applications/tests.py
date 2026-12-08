import tempfile

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import REVIEW_GROUP, User

from .models import Application, Category

MEDIA = tempfile.mkdtemp()
PDF = b"%PDF-1.4\n%test\n"


def pdf(name="a.pdf", content=PDF):
    return SimpleUploadedFile(name, content, content_type="application/pdf")


def job_post(**extra):
    data = {
        "full_name": "Test Person", "phone": "70000000", "date_of_birth": "1995-05-05",
        "address": "Lae", "province": "morobe", "course_category": "Business & Humanities", "position_applied": "Accountancy (Business Management)",
        "highest_qualification": "degree", "years_experience": "3",
        "categories": [Category.objects.first().pk],
        "docs-TOTAL_FORMS": "2", "docs-INITIAL_FORMS": "0", "docs-MIN_NUM_FORMS": "0", "docs-MAX_NUM_FORMS": "10",
        "docs-0-doc_type": "cv", "docs-0-file": pdf("cv.pdf"),
        "docs-1-doc_type": "cover_letter", "docs-1-file": pdf("letter.pdf"),
    }
    data.update(extra)
    return data


@override_settings(MEDIA_ROOT=MEDIA, REVIEW_APPROVALS_REQUIRED=2)
class PortalFlowTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("member@example.com", "pass-12345", first_name="Mem", last_name="Ber")
        group = Group.objects.get_or_create(name=REVIEW_GROUP)[0]
        self.r1 = User.objects.create_user("r1@example.com", "pass-12345", first_name="Rev", last_name="One")
        self.r2 = User.objects.create_user("r2@example.com", "pass-12345", first_name="Rev", last_name="Two")
        self.r1.groups.add(group)
        self.r2.groups.add(group)

    def submit_job(self):
        self.client.force_login(self.member)
        return self.client.post(reverse("apply", args=["job"]), job_post())

    def test_signup_creates_account_and_logs_in(self):
        response = self.client.post(reverse("signup"), {
            "first_name": "New", "last_name": "Person", "email": "New@Example.com",
            "password1": "a-strong-pass-123", "password2": "a-strong-pass-123",
        })
        self.assertRedirects(response, reverse("choose_type"))
        self.assertTrue(User.objects.filter(email="new@example.com").exists())

    def test_job_application_is_saved_with_documents(self):
        response = self.submit_job()
        self.assertRedirects(response, reverse("application_detail"))
        application = Application.objects.get(applicant=self.member)
        self.assertEqual(application.status, Application.Status.SUBMITTED)
        self.assertEqual(application.documents.count(), 2)

    def test_selected_categories_are_saved(self):
        chosen = list(Category.objects.order_by("sort_order").values_list("pk", flat=True)[:3])
        self.client.force_login(self.member)
        self.client.post(reverse("apply", args=["job"]), job_post(categories=chosen))
        application = Application.objects.get(applicant=self.member)
        self.assertEqual(sorted(application.categories.values_list("pk", flat=True)), sorted(chosen))

    def test_course_must_belong_to_the_chosen_category(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("apply", args=["job"]), job_post(course_category="Natural Resources"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Application.objects.exists())
        self.client.post(reverse("apply", args=["job"]), job_post(course_category="Natural Resources", position_applied="Sustainable Tropical Forestry"))
        app = Application.objects.get()
        self.assertEqual((app.course_category, app.position_applied), ("Natural Resources", "Sustainable Tropical Forestry"))

    def test_required_document_missing_blocks_submission(self):
        self.client.force_login(self.member)
        data = job_post(**{"docs-TOTAL_FORMS": "1"})
        data.pop("docs-1-doc_type")
        data.pop("docs-1-file")
        response = self.client.post(reverse("apply", args=["job"]), data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Application.objects.exists())

    def test_fake_pdf_is_rejected(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("apply", args=["job"]), job_post(**{"docs-1-file": pdf("letter.pdf", b"not a pdf")}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Application.objects.exists())

    def test_two_approvals_approve_the_application(self):
        self.submit_job()
        application = Application.objects.get(applicant=self.member)
        url = reverse("review_detail", args=[application.pk])
        vote = {"decision": "approve", "comment": "", "message_to_applicant": ""}

        self.client.force_login(self.r1)
        self.client.post(url, vote)
        application.refresh_from_db()
        self.assertEqual(application.status, Application.Status.UNDER_REVIEW)

        self.client.force_login(self.r2)
        self.client.post(url, vote)
        application.refresh_from_db()
        self.assertEqual(application.status, Application.Status.APPROVED)

    def test_request_info_then_resubmit_starts_new_round(self):
        self.submit_job()
        application = Application.objects.get(applicant=self.member)
        self.client.force_login(self.r1)
        self.client.post(reverse("review_detail", args=[application.pk]), {
            "decision": "request_info", "comment": "ID unclear", "message_to_applicant": "Upload a clearer ID.",
        })
        application.refresh_from_db()
        self.assertEqual(application.status, Application.Status.INFO_REQUESTED)

        self.client.force_login(self.member)
        data = job_post(**{"docs-TOTAL_FORMS": "0", "docs-INITIAL_FORMS": "2"})
        for i, doc in enumerate(application.documents.all()):
            data.pop(f"docs-{i}-file", None)
            data[f"docs-{i}-id"] = str(doc.pk)
            data[f"docs-{i}-application"] = str(application.pk)
            data[f"docs-{i}-doc_type"] = doc.doc_type
        data["docs-TOTAL_FORMS"] = "2"
        response = self.client.post(reverse("application_edit"), data)
        self.assertRedirects(response, reverse("application_detail"))
        application.refresh_from_db()
        self.assertEqual(application.status, Application.Status.SUBMITTED)
        self.assertEqual(application.round, 2)

    def test_members_cannot_use_review_pages_or_see_others_documents(self):
        self.submit_job()
        application = Application.objects.get(applicant=self.member)
        document = application.documents.first()

        other = User.objects.create_user("other@example.com", "pass-12345")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("review_queue")).status_code, 403)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 403)

        self.client.force_login(self.r1)
        self.assertEqual(self.client.get(reverse("document_download", args=[document.pk])).status_code, 200)
