from django import forms
from django.forms import inlineformset_factory

from applications.models import Application

from .models import ApplicationNote, ApplicationScore, Department, JobApplication, PortfolioLink, Vacancy


class ApplyForm(forms.ModelForm):
    """Job applicants send a note. Investors may also say how much they would like to invest."""

    class Meta:
        model = JobApplication
        fields = ["cover_note", "proposed_amount"]
        widgets = {"cover_note": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, investor=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not investor:
            del self.fields["proposed_amount"]
        else:
            self.fields["cover_note"].label = "Why you are interested"
            self.fields["proposed_amount"].min_value = 0

    def clean_proposed_amount(self):
        amount = self.cleaned_data.get("proposed_amount")
        if amount is not None and amount < 0:
            raise forms.ValidationError("Enter an amount of zero or more.")
        return amount


class VacancyForm(forms.ModelForm):
    new_department = forms.CharField(
        required=False, max_length=100, label="Or add a new department",
        help_text="Leave blank to use the department chosen above.",
    )

    class Meta:
        model = Vacancy
        fields = [
            "title", "department", "new_department", "location", "level", "employment_type",
            "audience", "closes_on", "status", "description", "requirements",
        ]
        widgets = {
            "closes_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "description": forms.Textarea(attrs={"rows": 6}),
            "requirements": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {"closes_on": "Closing date", "status": "Publish"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].required = False
        self.fields["status"].help_text = "Draft stays hidden. Open shows it in the feed until the closing date."

    def clean(self):
        cleaned = super().clean()
        new = (cleaned.get("new_department") or "").strip()
        if new:
            department = Department.objects.filter(name__iexact=new).first()
            cleaned["department"] = department or Department.objects.create(name=new)
        elif not cleaned.get("department"):
            self.add_error("department", "Choose a department or add a new one.")
        return cleaned


class PortfolioLinkForm(forms.ModelForm):
    class Meta:
        model = PortfolioLink
        fields = ["label", "url"]

    def clean_url(self):
        url = self.cleaned_data["url"]
        if not url.lower().startswith(("http://", "https://")):
            raise forms.ValidationError("Links must start with http:// or https://.")
        return url


LinkFormSet = inlineformset_factory(
    Application, PortfolioLink, form=PortfolioLinkForm, fields=["label", "url"], extra=2, max_num=6, validate_max=True, can_delete=True
)


class ScoreForm(forms.ModelForm):
    class Meta:
        model = ApplicationScore
        fields = ["skills", "experience", "education", "comment"]


class NoteForm(forms.ModelForm):
    class Meta:
        model = ApplicationNote
        fields = ["body"]
        labels = {"body": "Internal note"}
        widgets = {"body": forms.Textarea(attrs={"rows": 3})}


class StageForm(forms.Form):
    stage = forms.ChoiceField(choices=JobApplication.Stage.choices)
