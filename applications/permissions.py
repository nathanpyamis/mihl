from accounts.permissions import reviewer_required  # noqa: F401  (kept so older imports work)


def can_view_documents(user, application):
    """Who may open an application's documents.

    - the applicant
    - reviewers (and superusers)
    - recruiters, but only for job applicants who have applied to an opening.
      Investor documents (bank statements, company papers) stay with the reviewers.
    """
    if application.applicant_id == user.pk or user.is_reviewer:
        return True
    return (
        user.is_recruiter
        and application.application_type == "job"
        and application.job_applications.exists()
    )
