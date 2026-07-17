# CardioTrack CT-200 Backend API

This project provides a robust, production-ready backend API built with FastAPI, SQLAlchemy, and SQLite to ingest, version, structure, and analyze technical medical device manuals (specifically the CardioTrack CT-200 Technical and User Manual v1 and v2). It supports selection pinning, dynamic QA test case generation (integrated with Gemini), and impact-staleness detection with text diffs.

---

## 1. Directory Structure

```
Assignment/
├── data/
│   ├── ct200_manual.pdf                 # Version 1 manual
│   ├── ct200_manual_v2.pdf              # Version 2 manual
│   └── IMPORTANT_ASSIGNMENT_UPDATE.txt
├── src/
│   ├── __init__.py
│   ├── database.py                      # SQLAlchemy models and SQLite connection
│   ├── parser.py                        # PDF layout parser and hierarchy builder
│   ├── schemas.py                       # Pydantic request/response schemas
│   ├── versioning.py                    # Node matching and unified diff engine
│   ├── generator.py                     # Gemini LLM and heuristic fallback generator
│   └── main.py                          # FastAPI routing and application
├── tests/
│   ├── __init__.py
│   ├── test_parser.py                   # Parser irregularity unit tests
│   └── test_api.py                      # API endpoint integration tests
├── requirements.txt
├── approach.md                          # Technical approach and decision log
└── README.md                            # Setup and usage guide
```

---

## 2. Installation & Setup

1. **Clone/extract the project directory** and navigate to the project root:
   ```bash
   cd Assignment
   ```

2. **Install the dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure Environment Variables (Optional)**:
   Create a `.env` file in the root directory to configure the Gemini API key. If omitted, the backend automatically falls back to safe heuristic-based local test case generation:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   ```

---

## 3. Ingestion & Database Initialization

Initialize the database schema and ingest the PDF manuals for `v1` and `v2`:

```bash
# Initialize DB and ingest v1
python -c "from src.database import SessionLocal, init_db; from src.parser import ingest_document_version; init_db(); db = SessionLocal(); ingest_document_version(db, 'data/ct200_manual.pdf', 'v1')"

# Ingest v2
python -c "from src.database import SessionLocal; from src.parser import ingest_document_version; db = SessionLocal(); ingest_document_version(db, 'data/ct200_manual_v2.pdf', 'v2')"
```

---

## 4. Running the API

Start the local development server:

```bash
$env:PYTHONPATH="."
uvicorn src.main:app --reload
```

Open your browser and navigate to `http://127.0.0.1:8000/docs` to view the interactive Swagger API documentation.

---

## 5. Running the Test Suite

Run the parser unit tests and the API integration tests:

```bash
# Run PDF Parser irregularity tests
$env:PYTHONPATH="."
python tests/test_parser.py

# Run API endpoint and staleness checks integration tests
python tests/test_api.py
```

---

## 6. Key API Endpoints

### Browse API
- **`GET /nodes`**: Retrieve all top-level nodes for a version (defaults to latest).
- **`GET /nodes/{logical_id}`**: Retrieve a specific section, its body text, and its immediate children.
- **`GET /nodes/search?query={query}`**: Full-text search across section headings and body text.
- **`GET /nodes/{logical_id}/diff`**: Generate a change status and unified diff summary for a node between `v1` and `v2`.

### Selection API
- **`POST /selections`**: Submit and save a named set of section IDs, pinned to a specific version.
- **`GET /selections`**: List all saved selections.

### LLM Generation API
- **`POST /selections/{selection_id}/generate`**: Generate 3-5 QA test cases using Gemini based on selection contents. Includes API request caching.

### Retrieval API
- **`GET /selections/{selection_id}/test-cases`**: Retrieve test cases for a selection with dynamic staleness validation and text diffs against a target version.
- **`GET /nodes/{logical_id}/test-cases`**: Retrieve all test cases tracing back to a specific section ID with active staleness detection.
