# CampusVoice Milestone 8: voice assistant

M8 adds English/Telugu microphone questions to the student dashboard. Gemini transcribes the recording; Telugu transcripts are retained in Telugu, with a faithful English search query used to retrieve relevant English circular text. The transcript is submitted through the existing M7 grounded question service, so section access and circular citations continue to apply. The grounded answer remains visible as text, and Gemini TTS provides optional playback. A text question form remains available if microphone access or speech services fail.

No database migration is required for M8. Voice recordings are processed in memory and are not saved in CampusVoice. The existing M7 database and all M1–M7 tables remain unchanged.

## Windows PowerShell setup

From the project folder, with the Python 3.12 virtual environment activated:

```powershell
cd C:\Users\Dell\Downloads\CampusVoice
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -t . -v
python -m streamlit run streamlit_app.py
```

If this is a fresh M7 database that has not been migrated yet, run `python -m scripts.migrate_m7` before starting Streamlit; this command is idempotent and backs up the database before its first upgrade.

Set your Gemini key in the same PowerShell window before launching the app:

```powershell
$env:GEMINI_API_KEY = Read-Host "Paste your Gemini API key"
python -m streamlit run streamlit_app.py
```

In the student dashboard, choose **English** or **Telugu**, grant the browser microphone permission, record a short question, and press **Transcribe and ask**. The transcript, grounded response, and existing circular references are displayed together. The answer audio plays below the text when TTS succeeds. If the browser denies microphone permission, no audio is recorded, or a Gemini voice request fails, use **Type a question instead**; TTS failures do not hide the text answer.

## Verification limits

Automated tests use mocked Gemini responses to exercise both language paths, the audio request shape, service failures, M7 service handoff, citations, and student authorization. The microphone itself and live Gemini transcription/TTS endpoints require a browser microphone and a working Gemini API key; those were not exercised by the automated test run.
