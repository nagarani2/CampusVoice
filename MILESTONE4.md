# CampusVoice - Milestone 4: student circular inbox and acknowledgement

Students see the approved circulars sent to their section and acknowledge
them. Faculty see who has acknowledged and who is pending.

## 1. Database migration (read first)

`python -m scripts.migrate_m4` changes your database like this:

| Change | Purpose |
|---|---|
| New table `circular_sections` | Which sections each circular was sent to |
| New table `circular_acknowledgements` | Who acknowledged, and when (UTC) |
| New unique index on `circulars (college_id, id)` | Lets the new tables link safely to circulars |

- It first writes a backup to `data\campusvoice.before-m4-<time>.db`.
- It does not change or delete existing rows. It prints the row counts.
- Running it again changes nothing, and acknowledgements are kept.
- If a run is interrupted, run it again.
- Never delete `data\campusvoice.db`.

**Circulars approved before Milestone 4 have no section, so students cannot
see them yet.** The migration does not guess. The faculty member who approved
each one sends it from the **Acknowledgements** page (step 4).

## 2. Install (Windows PowerShell)

Stop the running app with `Ctrl+C` and download `campusvoice-milestone4.zip`
to your Downloads folder. Run these one line at a time.

```powershell
cd C:\Users\Dell\Downloads\CampusVoice

# Back up the whole project, including the database
robocopy . C:\Users\Dell\Downloads\CampusVoice-backup-before-m4 /E /XD .venv venv __pycache__

# -Force replaces project files. The ZIP contains no database or .venv.
Expand-Archive -Path "$HOME\Downloads\campusvoice-milestone4.zip" -DestinationPath . -Force

.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests -t . -v
```

Continue only if the tests end with `OK` (`Ran 179 tests`). The tests use
temporary databases and pretend Gemini replies. `missing ScriptRunContext`
warnings are harmless. No new libraries are needed.

If activation is blocked, first run
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned`.
If you edited project files after sharing them, `-Force` replaces those edits
(your backup keeps them).

## 3. Migrate, check and start

```powershell
python -m scripts.migrate_m4
python -m scripts.check_db
python -m streamlit run streamlit_app.py
```

Expected: `circulars: 2` from the migration, then `Circulars: 2`,
`Circular-section targets: 0` and `Acknowledgements: 0` from the check.

For AI extraction, set the key in the same terminal before starting:
`$env:GEMINI_API_KEY = Read-Host "Paste your Gemini API key"`.

## 4. Manual test

Demo password: the one you chose when seeding. College code: `GFDC`.

| Email | Role | Section(s) |
|---|---|---|
| `meera.faculty@example.edu` | Faculty | CSE-A, CSE-B |
| `ravi.faculty@example.edu` | Faculty | AIDS-A, ECE-A |
| `student01@example.edu` | Student | CSE-A |
| `student05@example.edu` | Student | CSE-A |
| `student02@example.edu` | Student | CSE-B |
| `admin@example.edu` | Admin | - |

1. Log in as the faculty member who approved your circulars. Choose
   **Acknowledgements** in the sidebar. A warning counts the unsent circulars.
2. Pick a circular, choose its sections (for Meera, try **CSE-A**), tick the
   confirmation box and click **Send to students**. Choose carefully: this
   cannot be changed later.
3. Log out. Log in as `student01`. The circular is in the **Circular inbox**.
4. Click **Acknowledge**. The date and time appear and the button goes away.
5. Log in as `student02`: that circular is not there.
6. Log in as the faculty member again: `student01` is under **Acknowledged
   students**, and the other CSE-A students are under **Pending students**.
7. New circulars: on **Upload circular**, choose the sections before you
   approve.
8. Log in as admin: the dashboard works as before.

## Rules and limits

- Approving now needs at least one section, chosen from your own sections.
- The free-text "Target audience" is only a description. The chosen sections
  decide who sees the circular.
- Sections cannot be changed after sending. Circulars cannot be edited or
  withdrawn.
- A student who changes section sees the new section's circulars. Earlier
  acknowledgements are kept.
- Pending lists include only active students. A student added later to a
  targeted section also appears as pending.
- Faculty see status only for their own circulars, and only for sections still
  assigned to them.
- Times are stored in UTC and shown in Indian Standard Time.
- Press **Refresh** to see new acknowledgements.
- Student data is never sent to Gemini. Only the text of an uploaded PDF is,
  so upload fictional circulars only.
- Not included: WhatsApp, reminders and notifications.

## Undo the upgrade

Stop the app. Restore the project folder from `CampusVoice-backup-before-m4`,
including `data\campusvoice.db`. Anything saved after the upgrade is lost.

## Files

Added:

| File | Purpose |
|---|---|
| `app/inbox_services.py` | Student inbox, acknowledgement and faculty status |
| `app/schema_check.py` | Detects a database that needs the upgrade |
| `app/time_utils.py` | UTC and Indian Standard Time helpers |
| `ui/inbox.py` | Student inbox screen |
| `ui/acknowledgements_page.py` | Faculty status and sending screen |
| `ui/text.py` | Shows saved text safely |
| `scripts/migrate_m4.py` | Backup and database upgrade |
| `tests/m4_helpers.py` | Shared test data |
| `tests/test_inbox.py` | Targeting, acknowledgement and access tests |
| `tests/test_inbox_ui.py` | Screen tests |
| `tests/test_migration_m4.py` | Upgrade and data preservation tests |
| `MILESTONE4.md` | This guide |

Modified:

| File | Change |
|---|---|
| `app/models.py` | Two new tables and one index |
| `app/circular_services.py` | Section checks, saving targets, sending old circulars |
| `ui/circular_page.py` | Section picker; shows where each circular was sent |
| `ui/dashboards.py` | Student dashboard shows the inbox |
| `streamlit_app.py` | Faculty menu has Acknowledgements |
| `scripts/migrate_m3.py` | Backup name can be reused by Milestone 4 |
| `scripts/init_db.py` | Leaves an older database for the migration |
| `scripts/helpers.py` | Mentions the Milestone 4 migration |
| `scripts/check_db.py` | Shows target and acknowledgement counts |
| `tests/m3_helpers.py` | Gives the second test faculty a section |
| `tests/test_circulars.py` | Test approvals choose sections |
| `tests/test_circular_ui.py` | Screen approvals choose a section |
| `tests/test_migration.py` | Old-database fixture leaves out new tables |
