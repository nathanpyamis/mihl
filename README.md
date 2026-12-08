# MIHL Website and Members Portal

Django project for Morobe Investment Holdings Limited: the public website plus the members portal.

## Public website

`/` Home, `/about/` About (mission, vision, values, the 12 business activities), `/investment/` Investment and Job Application (membership required, with login and join buttons; signed-in users are sent to the right next step), `/services/` Services. All use the shared top bar, header and footer (office, postal address, phone, email, hours).

Edit the wording in `pages/content.py`; the footer is `templates/_footer.html`. Nothing loads from the internet, so the site works offline.

## Portal layout

Every logged-in page uses a Domiex-style admin layout: a dark sidebar with grouped menu (Main, Investor, Careers, Administration, Website), a slim top bar, a title and breadcrumb row, then cards. The dashboard changes with who is signed in: investors get a welcome banner, four figures, a portfolio value chart with range tabs, a commitments progress bar, holdings table, allocation bars and news. Members get open vacancies and application status. Review committee members get the queue. New applicants get a four-step progress card. On phones the sidebar becomes a slide-in menu.

## What is in it

**Onboarding (step 1).** Members sign up with email and password, choose **Member (job applicant)** or **Investor**, fill in the registration form and upload PDFs. The Review Committee approves, declines or asks for more information.

**Investor track** (after approval): dashboard with total capital invested, current value, gain or loss, an asset allocation chart and a performance chart; a document vault (statements, tax forms, agreements, annual reports); capital commitments, capital calls and deposits; a news feed with announcements, quarterly letters and shareholder meetings.

**Job track** (after approval): a job board of vacancies created by admin, filterable by department, location and experience level; a profile page for CV, cover letters, certificates and portfolio links; applying to a vacancy; and a list of the member's applications with their status.

**Control panel (staff).** `/control/` links to the onboarding review queue, the hiring pipeline (ATS), deposit confirmation and the admin site. The ATS lets hiring staff score resumes (skills, experience, education, each 1 to 5), leave internal notes, and move candidates through Applied, Screening, Interview, Assessment, Offer, Hired or Not selected.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py makemigrations accounts applications investors careers shares
python manage.py migrate
python manage.py setup_roles                           # creates Reviewers, Recruiters, Board and the member categories (migrate also does this)
python manage.py createsuperuser                       # uses your email address
python manage.py runserver
```

Delete any old `db.sqlite3` and `private_media/` from the earlier version first. Personal data is now stored encrypted, so old rows cannot be read.

Run the tests with `python manage.py test`.

## Roles and groups

Sign in to `/admin/` as the superuser, open **Users**, pick a user and add them to a group (**Groups** field). The groups are created for you by `migrate` / `setup_roles`. Group names are matched ignoring upper/lower case. Nobody needs *Staff status* for these roles; only the superuser uses `/admin/`.

| Group | What members can do |
|---|---|
| **Reviewers** | Review onboarding applications (approve, decline, ask for more). See the **Members** directory and download lists. Open every applicant's documents. |
| **Recruiters** | Post, edit and close job openings and choose who can apply (job applicants, investors or both). See everyone applying, score them, add notes, move them through the pipeline, and download the review list or final list. Post news and notices. They never see investor documents or personal details. |
| **Board** | The chairman and directors. **Board overview** (members, finance, performance, recruitment), the **Members** directory with downloads, the feed, and posting news and notices. |
| *(superuser)* | Everything above, plus the admin site (holdings, valuations, vault, capital calls, deposits). |

Old installs: `setup_roles` renames the group "Review Committee" to "Reviewers" and keeps its members.

## What each account sees

- **Job applicants** (approved): Feed (openings for job applicants, news and notices), Job board, My applications, My profile (resume and cover letter).
- **Investors** (approved): Portfolio, Document vault, Capital and funding, Feed (openings for investors, news, notices, letters and meetings), My applications. They apply to openings as potential investors with a note and an optional amount.
- **Board, Reviewers, Recruiters**: Feed plus their own tools. Every feed post shows who posted it, the date and time, and for openings the closing date.

## Documents (PDF only)

- Job applicants upload only a **resume** and a **cover letter** (both required).
- Investors upload **proof of funds (bank statement)** (always required), and **company profile**, **IPA certificate** and **certificate of business or company name** (required when applying as a company), plus any other supporting documents.
- Everyone ticks the **categories** that fit them (mining, agriculture, forestry and the rest of MIHL's lines of business). Add or rename categories under **Categories** in the admin site.

## Application forms

The job, investor and share application forms are three-step forms (progress bar, Next/Back, checks on each step; they still work as one long page without JavaScript). The job form has a **course category** dropdown; choosing a category fills the **position applied for** dropdown with that category's courses. Edit the lists in `applications/courses.py`. Categories are chosen on tiles; the choice is stored on the application and used by the member lists.

## Member lists and downloads

**Members** (Reviewers and Board): tick one or more categories, choose investors, job applicants or both, and choose the **final list** (approved), the **review list** (waiting for a decision) or everyone. Download as PDF or CSV. **Hiring pipeline** (Recruiters) has review-list and final-list downloads for candidates. Every download is written to the audit log. CSV files neutralise spreadsheet formulas.

Investor-relations data entry (holdings, valuation snapshots, statements, commitments, capital calls) is done in the admin site. Deposits investors submit appear under **Deposits**: select them and run **Confirm selected deposits** once the money arrives.

## How review and hiring work

| Rule | Detail |
|---|---|
| Onboarding approval | `MIHL_APPROVALS_REQUIRED` reviewers must approve (default 2). One request for information returns the application to the applicant and starts a new round. Nobody reviews their own application. |
| Openings | Visible in the feed from the moment they are Open until the closing date. Draft, closed and expired openings are hidden. One application per person per opening. |
| Hiring pipeline | Recruiters only. Candidates never see scores or notes. |
| Documents | Recruiters can open documents only for job applicants who applied to an opening. Investor documents are for Reviewers. |

## Share purchases

Any signed-in member can apply to buy shares from **Shares** in the menu (or from the "How do you want to apply?" page). It follows MIHL's paper *Share Purchase Application Form*:

- **Personal purchase:** full name, gender, occupation, current residential address, father's and mother's village, ward, LLG and district, phone numbers, postal address, email, number of shares, total share purchase value, date of payment.
- **Group or enterprise purchase:** business or organisation name, nature of business, IPA registration number, street address, postal address, contact person and phone numbers, email, number of shares, total value, date of payment.
- **Official use only:** the Board approves or does not approve (the approver is recorded as the signature, with the date). The applicant is told not to pay until approved; the office then gives the account name and number. The Board marks **Payment received** when the money arrives.
- Applicants can edit while the Board has not decided, and download the form as a PDF that matches the paper layout (with the official-use block filled in once decided).
- **Reviewers and the Board** see the **Share applications** register with filters, and can download it as PDF or CSV. Only the **Board** decides. The Board overview shows share totals.
- Set `MIHL_SHARE_PRICE` (kina per share) if you want the total checked against the number of shares. The letterhead on the PDF form is `MIHL_FORM_CONTACT` in `config/settings.py`.

Personal details and the total value are encrypted in the database, like the rest of the portal.

## Security

- **Encryption at rest.** Personal details (phone, date of birth, address, cover letter, source of funds) and every money amount (holdings, valuations, commitments, capital calls, deposits) are encrypted in the database with Fernet (AES-128-CBC with HMAC-SHA256). Uploaded files are encrypted on disk with the same keys. Because of this, those fields cannot be searched or summed in SQL; the code adds them up in Python.
- **Keys.** Set `MIHL_ENCRYPTION_KEYS` (comma-separated, first key encrypts, all keys decrypt). Make one with `python manage.py generate_encryption_key`. **Back the key up separately from the database. If it is lost, the data cannot be recovered.** To rotate, put the new key first, keep the old one in the list, then re-save records. In development, with `DJANGO_DEBUG=1` and no key set, a key is derived from `DJANGO_SECRET_KEY`. With `DJANGO_DEBUG=0` the app refuses to start without a key.
- **Private files.** Files are never served from a public URL. Each download goes through a permission check and is written to the audit log.
- **Audit log.** Logins, failed logins, document and statement downloads, deposits, candidate record views, scores and stage changes are logged in `/admin/` under **Audit logs** (read-only).
- **In transit.** With `DJANGO_DEBUG=0` the app redirects to HTTPS, sets secure cookies and HSTS. Behind a proxy such as Render, also set `DJANGO_BEHIND_PROXY=1`.
- **Documents.** PDF only, 5 MB maximum (`MIHL_MAX_UPLOAD_MB`), file header checked.

Not included: login rate limiting, two-factor sign-in, email notifications (emails print to the console) and password reset.

## Settings (environment variables)

`DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (1/0), `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_HTTPS`, `DJANGO_BEHIND_PROXY`, `DJANGO_EMAIL_BACKEND`, `MIHL_ENCRYPTION_KEYS`, `MIHL_MAX_UPLOAD_MB`, `MIHL_APPROVALS_REQUIRED`, `MIHL_DEPOSIT_INSTRUCTIONS` (the bank details shown on the deposit form).

The project uses SQLite and no CDN assets, so it runs offline on one machine or a LAN. With `DJANGO_DEBUG=0`, serve `/static/` from a web server (run `collectstatic`). Back up `db.sqlite3`, `private_media/` and the encryption key, each stored separately.

## Application forms (Trimba-style)

The job, investor and share application forms now use a split-screen, step-by-step layout modelled on the
Trimba job application form: brand at top left, intro panel on the left, numbered steps on the right,
picture-style category tiles in a paged carousel, icon labels, radio boxes, dashed upload boxes and round
Back / pill Next buttons. Files: `templates/forms/` (`split_base.html`, `_tfield.html`, `_svg.html`),
`templates/applications/form.html`, `templates/shares/form.html`, `static/css/apply.css`, `static/js/apply.js`,
`accounts/templatetags/ui.py`. All icons are inline SVG; there are no CDN, font or library dependencies.
Without JavaScript every step shows on one page and the server validates as before. The dashboard is unchanged.

## Board finance: controls and reporting

**Phase 1, locked ledger.** Money is always `Decimal` (stored encrypted, so the column is text and is turned back
into `Decimal` on read; a plain `DecimalField` would put the amounts in the database in the clear). Holdings,
valuations, snapshots, commitments, capital calls and deposits cannot be deleted (model, queryset and admin),
their foreign keys are `PROTECT`, an approved value cannot be edited, and confirmed deposits are locked. A mistake
is fixed with a reversing entry (admin action on a confirmed deposit).

**Phase 2, maker-checker.** Two groups are created by `migrate` / `setup_roles`: **Finance makers**
(`submit_deposit`, `submit_valuation`) and **Finance checkers** (`approve_deposit`, `approve_valuation`).
Give staff users `is_staff` plus one of the groups. A maker checks a deposit and submits it, or adds a holding or
proposes a new value; a different person approves. The system refuses to let one person do both steps (superusers
included). Unapproved amounts do not count in any total.

**Phase 3, snapshots and background PDFs.** The Board page has "Freeze today's figures" and "Create PDF report".
They run on a background thread, with no broker. If the server restarts mid-job, run
`python manage.py run_report_jobs` (add `--loop` to keep it running as a worker). For month-end snapshots add a cron
entry: `python manage.py freeze_finance_snapshot`. A frozen snapshot never changes, and the trend line and the
"since last snapshot" arrows read from them. Set `MIHL_BACKGROUND_REPORTS=0` to disable the thread.

After pulling this update run `python manage.py makemigrations investors` then `migrate`.
