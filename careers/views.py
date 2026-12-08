from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Avg, F
from django.shortcuts import get_object_or_404, redirect, render

from accounts.audit import audit
from applications.forms import document_formset_class
from applications.models import Document, required_doc_types

from .forms import ApplyForm, LinkFormSet, NoteForm, ScoreForm, StageForm, VacancyForm
from .models import ApplicationNote, ApplicationScore, Department, JobApplication, StageChange, Vacancy
from .permissions import applicant_required, hiring_required, member_required


# ---------- approved job applicants and investors ----------

def _audience(user):
    return "investor" if user.is_approved_investor else "job"


@applicant_required
def job_board(request):
    audience = _audience(request.user)
    vacancies = Vacancy.open_vacancies(audience).select_related("department").select_related("posted_by")
    department = request.GET.get("department", "")
    location = request.GET.get("location", "")
    level = request.GET.get("level", "")
    if department.isdigit():
        vacancies = vacancies.filter(department_id=int(department))
    if location:
        vacancies = vacancies.filter(location=location)
    if level in Vacancy.Level.values:
        vacancies = vacancies.filter(level=level)

    applied_ids = set(request.user.application.job_applications.values_list("vacancy_id", flat=True))
    return render(request, "careers/job_board.html", {
        "vacancies": vacancies,
        "applied_ids": applied_ids,
        "departments": Department.objects.all(),
        "locations": Vacancy.open_vacancies(audience).order_by("location").values_list("location", flat=True).distinct(),
        "levels": Vacancy.Level.choices,
        "department": department, "location": location, "level": level,
    })


@applicant_required
def vacancy_detail(request, pk):
    audience = _audience(request.user)
    vacancy = get_object_or_404(Vacancy.open_vacancies(audience).select_related("department", "posted_by"), pk=pk)
    member = request.user.application
    investor = audience == "investor"
    existing = JobApplication.objects.filter(vacancy=vacancy, member=member).first()
    # Job applicants need a resume and a cover letter on their profile. Investors do not.
    have = set(member.documents.values_list("doc_type", flat=True))
    has_cv = investor or {"cv", "cover_letter"} <= have
    form = ApplyForm(request.POST or None, investor=investor)

    if request.method == "POST" and not existing:
        if not has_cv:
            messages.error(request, "Add your resume and cover letter to your profile before applying.")
        elif form.is_valid():
            application = form.save(commit=False)
            application.vacancy = vacancy
            application.member = member
            try:
                with transaction.atomic():
                    application.save()
            except IntegrityError:
                messages.info(request, "You have already applied for this vacancy.")
            else:
                messages.success(request, "Application sent. You can follow it under My applications.")
            return redirect("my_applications")

    return render(request, "careers/vacancy_detail.html", {
        "vacancy": vacancy, "form": form, "existing": existing, "has_cv": has_cv, "investor": investor,
    })


@applicant_required
def my_applications(request):
    applications = request.user.application.job_applications.select_related("vacancy", "vacancy__department")
    return render(request, "careers/my_applications.html", {"applications": applications})


@member_required
def member_profile(request):
    member = request.user.application
    DocFormSet = document_formset_class(extra=2, application_type="job")
    if request.method == "POST":
        docs = DocFormSet(request.POST, request.FILES, instance=member, prefix="docs")
        links = LinkFormSet(request.POST, instance=member, prefix="links")
        docs.required_types = required_doc_types("job")
        if docs.is_valid() & links.is_valid():
            with transaction.atomic():
                docs.save()
                links.save()
            messages.success(request, "Profile updated.")
            return redirect("member_profile")
    else:
        docs = DocFormSet(instance=member, prefix="docs")
        links = LinkFormSet(instance=member, prefix="links")
    return render(request, "careers/profile.html", {"member": member, "docs": docs, "links": links})


# ---------- hiring staff (ATS) ----------

@hiring_required
def ats_pipeline(request):
    queryset = JobApplication.objects.select_related("vacancy", "member", "vacancy__posted_by").annotate(
        avg_score=Avg(F("scores__skills") + F("scores__experience") + F("scores__education"))
    )
    vacancy = request.GET.get("vacancy", "")
    if vacancy.isdigit():
        queryset = queryset.filter(vacancy_id=int(vacancy))
    queryset = queryset.order_by(F("avg_score").desc(nulls_last=True), "created_at")

    columns = {value: {"label": label, "cards": []} for value, label in JobApplication.Stage.choices}
    for application in queryset:
        columns[application.stage]["cards"].append(application)
    return render(request, "careers/ats_pipeline.html", {
        "columns": columns.values(), "vacancies": Vacancy.objects.all(), "vacancy": vacancy,
    })


@hiring_required
def ats_detail(request, pk):
    application = get_object_or_404(
        JobApplication.objects.select_related("vacancy", "vacancy__department", "member", "member__applicant"), pk=pk
    )
    my_score = ApplicationScore.objects.filter(application=application, scorer=request.user).first()
    score_form = ScoreForm(instance=my_score, prefix="score")
    note_form = NoteForm(prefix="note")
    stage_form = StageForm(initial={"stage": application.stage}, prefix="stage")

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "score":
            score_form = ScoreForm(request.POST, instance=my_score, prefix="score")
            if score_form.is_valid():
                score = score_form.save(commit=False)
                score.application, score.scorer = application, request.user
                score.save()
                audit(request, "ats_score", f"job application {application.pk}")
                messages.success(request, "Score saved.")
                return redirect("ats_detail", pk=pk)
        elif action == "note":
            note_form = NoteForm(request.POST, prefix="note")
            if note_form.is_valid():
                note = note_form.save(commit=False)
                note.application, note.author = application, request.user
                note.save()
                messages.success(request, "Note added.")
                return redirect("ats_detail", pk=pk)
        elif action == "stage":
            stage_form = StageForm(request.POST, prefix="stage")
            if stage_form.is_valid():
                new_stage = stage_form.cleaned_data["stage"]
                if new_stage != application.stage:
                    with transaction.atomic():
                        StageChange.objects.create(
                            application=application, from_stage=application.stage, to_stage=new_stage, changed_by=request.user
                        )
                        application.stage = new_stage
                        application.save(update_fields=["stage", "updated_at"])
                    audit(request, "ats_stage_change", f"job application {application.pk} to {new_stage}")
                    messages.success(request, "Candidate moved.")
                return redirect("ats_detail", pk=pk)

    audit(request, "ats_view_candidate", f"job application {application.pk}")
    member = application.member
    return render(request, "careers/ats_detail.html", {
        "application": application,
        "member": member,
        "rows": member.recruiter_rows(),
        # Investor papers (bank statements, company documents) are for the reviewers only.
        "documents": member.documents.all() if member.is_job else [],
        "links": member.links.all(),
        "scores": application.scores.select_related("scorer"),
        "notes": application.notes.select_related("author"),
        "history": application.stage_changes.select_related("changed_by"),
        "score_form": score_form, "note_form": note_form, "stage_form": stage_form,
        "average": application.average_score(),
    })


# ---------- recruiters: openings ----------

@hiring_required
def openings_manage(request):
    from django.db.models import Count

    openings = Vacancy.objects.select_related("department", "posted_by").annotate(applicant_count=Count("applications"))
    return render(request, "careers/openings_manage.html", {"openings": openings})


def _save_opening(request, instance=None):
    form = VacancyForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        opening = form.save(commit=False)
        if opening.posted_by_id is None:
            opening.posted_by = request.user
        opening.save()
        audit(request, "opening_saved", f"vacancy {opening.pk}")
        messages.success(request, "Opening saved." if instance else "Opening posted.")
        return None, redirect("openings_manage")
    return form, None


@hiring_required
def opening_create(request):
    form, done = _save_opening(request)
    if done:
        return done
    return render(request, "careers/opening_form.html", {"form": form, "editing": False})


@hiring_required
def opening_edit(request, pk):
    opening = get_object_or_404(Vacancy, pk=pk)
    form, done = _save_opening(request, opening)
    if done:
        return done
    return render(request, "careers/opening_form.html", {"form": form, "editing": True, "opening": opening})
