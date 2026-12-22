# CivicPulse AI Backend

This is the backend service for CivicPulse AI, an open-source multilingual civic decision intelligence layer. It provides the REST API for the frontend cockpit, handling citizen feedback analysis, priority scoring, and policy simulations.

## Tech Stack
- **Framework**: FastAPI (Python 3.10+)
- **Server**: Uvicorn
- **Database**: SQLite via SQLAlchemy 2.x (WAL mode, connection-pooled)
- **Validation**: Pydantic v2 & pydantic-settings
- **AI Integration**: Google GenAI SDK (`google-genai`)
- **Testing**: Pytest, pytest-asyncio, httpx
- **Linting & Formatting**: Ruff

## Getting Started

### Prerequisites
- Python 3.10 or higher (Python 3.12 recommended)

### Installation
1. Navigate to the backend directory:
   ```bash
   cd backend
   ```
2. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

### Running the Server
Start the development server with live reload:
```bash
uvicorn app.main:app --reload --port 8000
```
The API will be available at `http://localhost:8000`. 
Interactive OpenAPI documentation is automatically generated at `http://localhost:8000/docs`.

### Testing & Quality
Run the test suite:
```bash
pytest
```
Run the Ruff linter:
```bash
ruff check .
```

## Project Structure
- `app/`: Contains the FastAPI application, routes, models, and core logic (such as `services/`, `core/`).
- `app/db.py`: SQLAlchemy engine, scoped session, and ORM model for grievance persistence.
- `tests/`: Contains the pytest test suite for ensuring API reliability.

## Database

Grievance records are persisted to a local SQLite database via SQLAlchemy 2.x.

- **Location**: `data/civicpulse.db` (created automatically on first run)
- **Config**: Set `DATABASE_URL` env var to override (default: `sqlite:///./data/civicpulse.db`)
- **Performance**: WAL journal mode, `synchronous=NORMAL`, `busy_timeout=5000ms`, indexed on `status`, `region_id`, `citizen_request_id`
- **Seed data**: 5 demo grievances are auto-inserted when the table is empty
