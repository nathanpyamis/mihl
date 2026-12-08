from django import forms

from investors.models import NewsPost


class NewsPostForm(forms.ModelForm):
    class Meta:
        model = NewsPost
        fields = ["kind", "title", "body", "meeting_at", "meeting_location", "attachment"]
        widgets = {
            "body": forms.Textarea(attrs={"rows": 6}),
            "meeting_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }
        labels = {"kind": "Type", "attachment": "Attachment (PDF, optional)"}
        help_texts = {
            "kind": "Quarterly letters and meetings are shown to investors, staff and the board only.",
            "meeting_at": "Meetings only.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["meeting_at"].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("kind") == NewsPost.Kind.MEETING and not cleaned.get("meeting_at"):
            self.add_error("meeting_at", "Enter the date and time of the meeting.")
        return cleaned
