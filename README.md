# CivicSignal AI — Autonomous Civic Issue Intelligence & Resolution Platform

> **AI Agent Hackathon 2026 MVP** — A complete, working Flask web application connecting citizens, an agentic Google Gemini analysis pipeline (`google-genai`), duplicate detection, Google Maps integration, and a human-approved administrator workflow.

---

## Features Implemented

- **Citizen Portal**: Registration, login, logout, profile management, personalized KPI dashboard, notifications, complaint submission, and real-time status tracking timeline.
- **Report a Problem**: Title, description, category, optional photo upload (validated with Pillow + UUID filenames), manual location entry, browser GPS detection, and interactive Google Maps pin picker (with transparent fallback when no Maps key is set).
- **Gemini AI Complaint Analysis Agent** (`services/gemini_service.py`):
  - Uses the official **`google-genai`** Python SDK with structured JSON output and real **Gemini function/tool calling**.
  - Editable review panel with **Approve & Submit**, **Edit Details**, and **Re-analyze**.
  - Transparent rule-based fallback executes the exact same modular Python tools when `GEMINI_API_KEY` is not yet configured—and clearly labels results so fallback output is never mistaken for a live Gemini response.
- **7 Modular Agent Backend Tools** (`services/agent_service.py`):
  1. `classify_issue()`
  2. `extract_location()`
  3. `find_similar_reports()`
  4. `calculate_priority()`
  5. `recommend_department()`
  6. `create_civic_case()` *(strictly admin-authorized)*
  7. `request_admin_approval()`
- **Duplicate / Related Complaint Detection** (`services/duplicate_service.py`): Combines TF-IDF cosine similarity (`scikit-learn`), synonym overlap, category matching, and Haversine GPS distance. Never deletes or merges original complaints automatically.
- **Admin Dashboard**: KPI overview, search & filter all complaints, inspect AI analysis & tool trace, confirm/reject duplicate links, approve AI recommendations to create `CivicCase` records, modify department assignments, reject reports with reason, update status, Chart.js analytics, CSV export, interactive Google Maps marker view, and audit Activity Logs.
- **Security**: Werkzeug password hashing, Flask-WTF CSRF protection, role-based access control (`@admin_required`), strict citizen data isolation, authenticated photo serving (`/uploads/<filename>`), and server-side-only Gemini credentials.

> **Demo Note:** Internal department routing and sample seeded records are **simulated** for hackathon demonstration. No real government department API is claimed.

---

## Windows Setup (Inside `venv`)

1. **Activate the virtual environment**:
   ```powershell
   venv\Scripts\activate
   ```
   Verify Python comes from `venv`:
   ```powershell
   python -c "import sys; print(sys.executable)"
   ```

2. **Install dependencies inside `venv`**:
   ```powershell
   python -m pip install -r requirements.txt
   ```

3. **Configure your API keys in `.env`**:
   A `.env` file has been created from `.env.example` (never commit `.env` to Git). Open `.env` and replace:
   - `GEMINI_API_KEY=YOUR_GEMINI_API_KEY` → Your Google AI Studio Gemini API key
   - `GEMINI_MODEL=gemini-2.5-flash` → Any supported Gemini model on your key
   - `GOOGLE_MAPS_API_KEY=YOUR_GOOGLE_MAPS_API_KEY` → Your Google Maps JavaScript API key *(restrict by HTTP referrer in Google Cloud Console)*
   - `SECRET_KEY=YOUR_SECRET_KEY` → A long random secret string

   > **Important:** `GEMINI_API_KEY` is used **only on the Flask server** and is never exposed in HTML or JavaScript.

4. **Initialize demo accounts & sample complaints**:
   ```powershell
   python seed.py
   ```
   Demo login credentials (change passwords before any public deployment):
   - **Admin Portal** (`/admin/login`): `admin@civicsignal.demo` / value of `DEMO_ADMIN_PASSWORD` in `.env` (default `AdminDemo@2026!`)
   - **Citizen Portal** (`/login`): `citizen@civicsignal.demo` / `CitizenDemo@2026!`

5. **Run the application**:
   ```powershell
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

---

## Running Automated Tests

```powershell
venv\Scripts\python.exe -m unittest discover -s tests -v
```

---

## Project Structure

```
civic complain/
├── app.py                  # Flask factory & entry point
├── config.py               # Environment & security configuration
├── extensions.py           # SQLAlchemy, LoginManager, CSRFProtect
├── forms.py                # WTForms validators
├── seed.py                 # Safe demo admin + sample complaints initializer
├── requirements.txt        # Dependencies (install inside venv)
├── .env.example            # API key template
├── .gitignore              # Keeps .env, venv/, DB & uploads out of Git
├── models/                 # User, Complaint, AIAnalysis, CivicCase, Department, RelatedComplaint, ComplaintHistory, Notification, ActivityLog
├── routes/                 # auth, citizen, complaints, ai_routes, admin
├── services/               # gemini_service, agent_service, duplicate_service, priority_service, department_service, location_service, file_service
├── templates/              # base, auth/, citizen/, admin/, complaints/, errors/
├── static/                 # css/style.css, js/app.js, js/maps.js, js/ai_analysis.js
├── uploads/                # Secure UUID-renamed image storage
├── instance/               # SQLite database (civicsignal.db)
└── tests/                  # Automated integration & security tests
```
