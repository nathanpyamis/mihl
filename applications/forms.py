import os
from datetime import date

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory

import json

from django.utils.safestring import mark_safe

from .courses import COURSE_CATEGORIES, COURSES_BY_CATEGORY
from .models import Application, Category, Document, Review, allowed_doc_types, required_doc_types
from .validators import validate_pdf

COMMON_FIELDS = ["full_name", "phone", "date_of_birth", "address", "province"]
# `categories` must be listed so that ModelForm.save_m2m() stores it.
WITH_CATEGORIES = COMMON_FIELDS + ["categories"]


class BaseApplicationForm(forms.ModelForm):
    SPECIFIC_FIELDS = []
    REQUIRED_SPECIFIC = []

    class Meta:
        model = Application
        fields = WITH_CATEGORIES
        widgets = {"date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    categories = forms.ModelMultipleChoiceField(
        queryset=Category.objects.all(),
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Categories",
        help_text="Tick every line of business that applies to you.",
        error_messages={"required": "Choose at least one category."},
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.REQUIRED_SPECIFIC:
            self.fields[name].required = True

    def common_fields(self):
        return [self[name] for name in COMMON_FIELDS]

    def specific_fields(self):
        return [self[name] for name in self.SPECIFIC_FIELDS]

    def category_field(self):
        return self["categories"]

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if len(phone) > 30:
            raise ValidationError("Enter a shorter phone number.")
        return phone

    def clean_date_of_birth(self):
        dob = self.cleaned_data["date_of_birth"]
        today = date.today()
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if age < 18:
            raise ValidationError("You must be 18 or older to apply.")
        if age > 100:
            raise ValidationError("Check the date of birth.")
        return dob


class JobApplicationForm(BaseApplicationForm):
    SPECIFIC_FIELDS = ["course_category", "position_applied", "highest_qualification", "years_experience"]
    REQUIRED_SPECIFIC = ["highest_qualification", "years_experience"]

    course_category = forms.ChoiceField(
        label="Course category",
        choices=[("", "Choose a category")] + [(name, name) for name, _ in COURSE_CATEGORIES],
    )
    position_applied = forms.ChoiceField(
        label="Position applied for",
        choices=[("", "Choose a course or trade")] + [(name, [(c, c) for c in courses]) for name, courses in COURSE_CATEGORIES],
        help_text="Pick the course category first. The courses in that category then appear.",
    )

    class Meta(BaseApplicationForm.Meta):
        fields = WITH_CATEGORIES + ["course_category", "position_applied", "highest_qualification", "years_experience"]
        widgets = {
            **BaseApplicationForm.Meta.widgets,
            "years_experience": forms.NumberInput(attrs={"min": 0, "max": 60}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course_category"].widget.attrs["data-course-category"] = ""
        self.fields["position_applied"].widget.attrs["data-course-select"] = ""

    def courses_json(self):
        """Category -> courses, for the script that fills the second dropdown."""
        return mark_safe(json.dumps({name: courses for name, courses in COURSE_CATEGORIES}).replace("<", "\\u003c"))

    def clean(self):
        cleaned = super().clean()
        category, course = cleaned.get("course_category"), cleaned.get("position_applied")
        if category and course and course not in COURSES_BY_CATEGORY.get(category, []):
            self.add_error("position_applied", "Choose a course from the category you selected.")
        return cleaned


class InvestorApplicationForm(BaseApplicationForm):
    SPECIFIC_FIELDS = ["investor_type", "organisation_name", "investment_range", "source_of_funds"]
    REQUIRED_SPECIFIC = ["investor_type", "investment_range", "source_of_funds"]

    class Meta(BaseApplicationForm.Meta):
        fields = WITH_CATEGORIES + ["investor_type", "organisation_name", "investment_range", "source_of_funds"]
        widgets = {**BaseApplicationForm.Meta.widgets, "source_of_funds": forms.Textarea(attrs={"rows": 4})}

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("investor_type") == Application.InvestorType.COMPANY and not cleaned.get("organisation_name"):
            self.add_error("organisation_name", "Enter the name of your company or organisation.")
        return cleaned


FORM_FOR_TYPE = {
    Application.Type.JOB.value: JobApplicationForm,
    Application.Type.INVESTOR.value: InvestorApplicationForm,
}


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["doc_type", "file"]
        widgets = {"file": forms.FileInput(attrs={"accept": "application/pdf,.pdf"})}

    def __init__(self, *args, allowed_types=None, **kwargs):
        super().__init__(*args, **kwargs)
        if allowed_types is not None:
            labels = dict(Document.Type.choices)
            keep = list(allowed_types)
            if self.instance.pk and self.instance.doc_type not in keep:
                keep.append(self.instance.doc_type)  # an older upload stays editable
            self.fields["doc_type"].choices = [("", "Choose document type")] + [(k, labels[k]) for k in keep]

    def clean_file(self):
        upload = self.cleaned_data.get("file")
        if isinstance(upload, UploadedFile):  # a new upload (existing files are already validated)
            validate_pdf(upload)
            self.instance.original_name = os.path.basename(upload.name)[:200]
        return upload


class BaseDocumentFormSet(BaseInlineFormSet):
    required_types = frozenset()

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        present = set()
        for form in self.forms:
            data = getattr(form, "cleaned_data", None)
            if data and not data.get("DELETE") and data.get("file"):
                present.add(data["doc_type"])
        missing = set(self.required_types) - present
        if missing:
            labels = dict(Document.Type.choices)
            names = ", ".join(labels[m] for m in sorted(missing))
            raise ValidationError(f"Upload the required documents: {names}.")


def document_formset_class(extra, application_type=None):
    """`application_type` limits which document types can be chosen (job: resume and cover letter)."""
    formset = _document_formset_class(extra)
    if application_type is not None:
        allowed = allowed_doc_types(application_type)

        class Limited(formset):
            def get_form_kwargs(self, index):
                kwargs = super().get_form_kwargs(index)
                kwargs["allowed_types"] = allowed
                return kwargs

        return Limited
    return formset


def _document_formset_class(extra):
    return inlineformset_factory(
        Application,
        Document,
        form=DocumentForm,
        formset=BaseDocumentFormSet,
        fields=["doc_type", "file"],
        extra=extra,
        max_num=10,
        validate_max=True,
        can_delete=True,
    )


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ["decision", "comment", "message_to_applicant"]
        widgets = {
            "decision": forms.RadioSelect,
            "comment": forms.Textarea(attrs={"rows": 3}),
            "message_to_applicant": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["decision"].choices = Review.Decision.choices  # no blank option

    def clean(self):
        cleaned = super().clean()
        decision = cleaned.get("decision")
        if decision in (Review.Decision.REJECT, Review.Decision.REQUEST_INFO) and not cleaned.get("comment"):
            self.add_error("comment", "Add a reason for the committee record.")
        if decision == Review.Decision.REQUEST_INFO and not cleaned.get("message_to_applicant"):
            self.add_error("message_to_applicant", "Tell the applicant what to add or fix.")
        return cleaned
