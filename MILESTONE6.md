# CampusVoice Milestone 6: reminders and notifications

M6 creates in-app deadline reminders three days and one day before explicit ISO deadlines in approved circulars. Reminder records also track the existing local WhatsApp simulation. Only active students in the circular's selected sections receive in-app reminders; WhatsApp status is `skipped` unless that student has opted in. No external WhatsApp service is contacted.

## Upgrade and start (Windows PowerShell)

From the project folder, with the CampusVoice virtual environment activated:

```powershell
python -m unittest discover -s tests -t . -v
python -m scripts.migrate_m6
python -m streamlit run streamlit_app.py
```

`migrate_m6` makes `data\campusvoice.before-m6-<timestamp>.db` before adding `circular_reminders`. Existing tables and rows are retained. It is safe to run again.

## Run reminders automatically each day

Use Windows Task Scheduler to create a daily task that starts the reminder processor:

- **Program:** `C:\Users\Dell\Downloads\CampusVoice\.venv\Scripts\python.exe`
- **Arguments:** `-m scripts.run_reminders`
- **Start in:** `C:\Users\Dell\Downloads\CampusVoice`

Run the task once per day. The processor checks approved circular deadlines and is idempotent, so rerunning on the same day does not duplicate reminders. It reads explicit dates formatted as `YYYY-MM-DD` at the beginning of a line, optionally followed by `: description`; ambiguous free-text dates are ignored.

Students see reminders in **Deadline reminders** on their dashboard. Faculty can inspect per-student channel status and attempt counts under **Reminder history**. Failed channels can be retried there.
