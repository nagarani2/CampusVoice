# CampusVoice Milestone 7: grounded AI questions

Students can ask about circulars approved and sent to their current section. Retrieval is limited to those circulars. Gemini receives only matching evidence excerpts and is instructed to refuse when the excerpts do not support an answer. Source titles and page numbers come from stored circular records; page citations are shown only when extracted page text exists. No-answer questions are kept for assigned faculty to review or resolve.

## Windows PowerShell upgrade

From the project folder, with the Python 3.12 environment activated:

```powershell
python -m unittest discover -s tests -t . -v
python -m scripts.migrate_m7
python -m streamlit run streamlit_app.py
```

The migration creates a timestamped `data\campusvoice.before-m7-<timestamp>.db` backup, then adds `circular_source_pages` and `student_questions`. It is idempotent and checks existing table row counts. It does not reset the database. Existing circulars keep their approved fields; original PDF page text is available for citations for PDFs approved after this upgrade. Older circulars can be cited by title and approved-field excerpt, without a page number.

Set `GEMINI_API_KEY` in the same PowerShell terminal before launching the app to enable answers:

```powershell
$env:GEMINI_API_KEY = Read-Host "Paste your Gemini API key"
python -m streamlit run streamlit_app.py
```

Questions with no matching evidence are answered with a clear not-available message and saved for faculty review. Duplicate form submissions reuse a per-session submission key. Faculty can review or resolve questions only from their assigned sections.
