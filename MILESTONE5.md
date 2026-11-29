# CampusVoice Milestone 5: WhatsApp simulation

Milestone 5 adds student number registration with consent, simulated circular notifications, faculty status tracking, and retry bookkeeping. **No WhatsApp or Meta API is used; delivery never leaves the local database.**

## Windows PowerShell setup

From the project folder (skip virtual environment creation if `.venv` already exists):

```powershell
cd C:\Users\Dell\Downloads\CampusVoice
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -t . -v
python -m scripts.migrate_m5
python -m streamlit run streamlit_app.py
```

The migration makes a timestamped `data\campusvoice.before-m5-*.db` backup before adding `whatsapp_registrations` and `whatsapp_notifications`. It is safe to rerun and does not remove or rewrite existing records. Run it against the current Milestone 4 database before starting the app. Do not delete `data\campusvoice.db`.

Students can register/update or withdraw consent from their dashboard. Faculty select **WhatsApp notifications** to simulate sending to active, consenting students in the circular's target sections and inspect status and attempt counts. Use the explicit **Simulate one delivery failure** option to test the failed status and retry button; successful simulated deliveries are recorded as `sent`.

## Tests

Run `python -m unittest discover -s tests -t . -v`. The tests use temporary databases and do not modify the live database.
