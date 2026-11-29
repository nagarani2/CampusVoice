# CampusVoice - Milestone 3: circular upload and AI extraction

Faculty can upload a circular PDF, extract its details with Gemini or type
them, review them, and approve them. Approved circulars are saved in SQLite.

## 1. Database migration (read first)

- Adds **one new table, `circulars`**. Existing tables and rows are not changed.
- `python -m scripts.migrate_m3` first writes a backup to
  `data\campusvoice.before-m3-<time>.db`.
- Running it again changes nothing.
- Never delete `data\campusvoice.db`.

## 2. Install (Windows PowerShell)

Stop the running app with `Ctrl+C`, and download `campusvoice-milestone3.zip`
to your Downloads folder.

```powershell
cd C:\Users\Dell\Downloads\CampusVoice

# Back up the whole project, including the database
robocopy . C:\Users\Dell\Downloads\CampusVoice-backup-m2 /E /XD .venv venv __pycache__

# -Force replaces the project files. The ZIP contains no database or .venv.
Expand-Archive -Path "$HOME\Downloads\campusvoice-milestone3.zip" -DestinationPath . -Force

.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If activation is blocked, first run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`.
If you edited project files after sharing them, `-Force` replaces those edits
(your backup keeps them).

## 3. Migrate and check

```powershell
python -m scripts.migrate_m3
python -m scripts.check_db
python -m unittest discover -s tests -t . -v
```

Expected: 4 sections, 23 users, your saved circular count (`0` on a new
setup), then `Ran 101 tests` and `OK`.
The tests use temporary databases and pretend Gemini replies.
`missing ScriptRunContext` warnings are harmless.

## 4. Set the Gemini key and start

Create an API key in Google AI Studio. In the same terminal:

```powershell
$env:GEMINI_API_KEY = Read-Host "Paste your Gemini API key"
python -m streamlit run streamlit_app.py
```

- The key lasts until you close that terminal. Never put it in a project file.
- The default model is `gemini-3.8-flash`. To use another:
  `$env:GEMINI_MODEL = "model-name"`.
- Without a key, upload still works and you type the details.
- On Gemini's free tier, Google may use what you send to improve its products.
  Use fictional circulars only.

## 5. Demo logins

College code: `GFDC`. The password is the one you chose when seeding.

| Role | Email | Upload page |
|---|---|---|
| Faculty | `meera.faculty@example.edu` | Yes |
| Faculty | `ravi.faculty@example.edu` | Yes |
| Admin | `admin@example.edu` | No |
| Student | `student01@example.edu` | No |

## 6. Manual test

1. Log in as Meera and choose **Upload circular** in the sidebar.
2. Upload `sample_data\sample_circular.pdf` and click **Extract with AI**.
3. Compare the fields with the PDF: fee deadline 4 Dec 2026, hall tickets
   8 Dec, report mistakes by 9 Dec, exams 10-12 Dec. Check the Telugu summary.
4. Edit a field, tick the confirmation box and click **Approve and save**.
5. A green success message appears and the circular is listed below.
6. Upload the same PDF again: it is rejected as already approved.
7. Upload `sample_data\scanned_circular.pdf`: a warning appears and you can
   enter the details manually.
8. Log in as Ravi: Meera's circulars are not listed.
9. Log in as admin and student: there is no upload page.

If step 2 shows a Gemini warning, the terminal shows the error code.

### Slow or busy Gemini

- Each attempt may take up to about 2 minutes.
- Errors 503 and 504 are tried 3 times in total, waiting about 2 and then 4
  seconds. In the worst case this takes a little over 6 minutes.
- Other errors, and a lost or silent connection, are not retried.
- If all attempts fail, type the details. To try AI again, click
  **Discard draft** and upload the PDF again.

## Rules and limits

- PDF only, at most 10 MB, 20 pages and 60,000 characters of text.
- Scanned (image-only) and password-protected PDFs need manual entry.
- Title, target audience and English summary are required. Dates, actions and
  Telugu summary may be empty.
- The same PDF file can be approved once per college.
- The PDF file itself is not stored, only its name, fingerprint and details.
- Unapproved drafts are lost on logout or page refresh.
- Students and admins cannot view circulars yet.
- Saved circulars cannot yet be edited or withdrawn.
- PyMuPDF is licensed under AGPL or a commercial licence. Check this before
  distributing or hosting the project.

## Files

Added:

| File | Purpose |
|---|---|
| `app/circular_schemas.py` | Circular data and length limits |
| `app/pdf_service.py` | Upload checks and PDF text extraction |
| `app/ai_service.py` | Gemini request and error handling |
| `app/circular_services.py` | Drafts, approval, listing and access checks |
| `ui/circular_page.py` | Faculty upload and review page |
| `scripts/migrate_m3.py` | Backup and database upgrade |
| `sample_data/sample_circular.pdf` | Fictional circular with text |
| `sample_data/scanned_circular.pdf` | Image-only copy for fallback testing |
| `tests/m3_helpers.py` | Shared test helpers |
| `tests/test_pdf_and_ai.py` | PDF and Gemini tests |
| `tests/test_circulars.py` | Saving, fallback and access tests |
| `tests/test_circular_ui.py` | Upload and approval screen tests |
| `tests/test_migration.py` | Migration tests |
| `tests/test_ai_retry.py` | Gemini timeout, retry and safe message tests |
| `MILESTONE3.md` | This guide |

Modified:

| File | Change |
|---|---|
| `app/models.py` | New `Circular` table |
| `ui/dashboards.py` | Faculty message points to the upload page |
| `streamlit_app.py` | Page menu for faculty |
| `scripts/check_db.py` | Shows the circular count |
| `scripts/helpers.py` | Mentions the migration if a table is missing |
| `requirements.txt` | Adds PyMuPDF and google-genai; needs Streamlit 1.56+ |
| `.streamlit/config.toml` | 10 MB upload limit |
