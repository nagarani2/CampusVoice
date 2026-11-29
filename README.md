# CampusVoice - Milestone 1

The database foundation: tables, user roles, password hashing, demo data and
CSV student import. There is no web app or API in this milestone.

All commands are for Windows PowerShell. Run them from the `campusvoice`
folder (the one containing this file).

## 1. Activate the virtual environment

```powershell
cd C:\path\to\campusvoice
py -3.12 -m venv .venv          # Skip if you already have a virtual environment
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1    # Change the path if yours is somewhere else
python --version                # Should show Python 3.12.x
```

## 2. Install the libraries

```powershell
python -m pip install -r requirements.txt
```

## 3. Create the database

```powershell
python -m scripts.init_db
```

## 4. Add the demo data

```powershell
python -m scripts.seed
```

Type a temporary demo password (at least 8 characters) twice. All new demo
accounts get this password. It is not shown while typing.

## 5. Check the data and test a login

```powershell
python -m scripts.check_db
python -m scripts.check_db --email admin@example.edu
```

Expected after seeding: 4 sections, 23 users (1 admin, 2 faculty,
20 students) and 4 faculty-section links.

## 6. Test a failing import

```powershell
python -m scripts.import_students --college-code GFDC --file sample_data\students_with_errors.csv
```

Expected: errors for lines 3, 4 and 5, and nothing is saved (not even the
valid line 2).

## 7. Import the sample roster

```powershell
python -m scripts.import_students --college-code GFDC --file sample_data\students.csv
python -m scripts.check_db
```

Expected: `Imported 5 students.`, then 25 students and 28 users.
Running the same import again fails because those students already exist.

## Optional: set the password without a prompt

```powershell
$env:CAMPUSVOICE_PASSWORD = Read-Host "Temporary demo password"
# ...run seed or import...
Remove-Item Env:CAMPUSVOICE_PASSWORD
```

`Read-Host` shows what you type. Use this only for demo data.

## Start again from an empty database

This permanently deletes the local data. Close programs using the database
first.

```powershell
Remove-Item .\data\campusvoice.db
python -m scripts.init_db
python -m scripts.seed
```

Do this too if you edit `app/models.py`: `init_db` creates missing tables but
does not change existing ones.

## CSV format

```text
roll_number,full_name,email,section_name
GF26021,Neel Demo,student21@example.edu,CSE-A
```

- Sections must already exist in the college.
- Roll numbers use letters, digits and hyphens (3 to 20 characters).
- Roll numbers and emails must be unique within a college.
- In Excel, save as **CSV UTF-8**.

## Files

| File | Purpose |
|---|---|
| `requirements.txt` | Libraries to install |
| `.gitignore` | Keeps the database, secrets and virtual environment out of Git |
| `app/__init__.py` | Marks `app` as a Python package |
| `app/database.py` | SQLite connection, sessions and base model |
| `app/models.py` | Database tables and user roles |
| `app/security.py` | Password rules, bcrypt hashing and checking |
| `app/schemas.py` | Input validation with Pydantic |
| `app/services.py` | Safe functions to create users, students and assignments |
| `scripts/__init__.py` | Marks `scripts` as a Python package |
| `scripts/helpers.py` | Table check and password prompt |
| `scripts/init_db.py` | Creates the tables |
| `scripts/seed.py` | Adds fictional demo data |
| `scripts/import_students.py` | Imports a CSV roster |
| `scripts/check_db.py` | Shows counts and tests a login |
| `sample_data/students.csv` | Valid sample roster |
| `sample_data/students_with_errors.csv` | Broken roster for testing |

## Tenant separation: what it does and does not do

- Records carry a `college_id`, and the database rejects links between
  records of different colleges.
- It does **not** filter queries automatically. Every query you write later
  must filter by the logged-in user's `college_id`.
- The database does not check roles on links. Create students and faculty
  assignments through `app/services.py`, which does.

## Troubleshooting

- `No module named 'app'` or `'scripts'`: run commands from the project root
  using `python -m scripts.name`.
- `No module named 'sqlalchemy'` (or `bcrypt`, `email_validator`): activate
  the virtual environment and repeat step 2.
- `database is locked`: close any database viewer that is editing the file.
