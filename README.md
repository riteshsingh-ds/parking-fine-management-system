# Parking Fine Record Management System

A multi-organization parking operations platform for campus, private-facility and public/municipal-style parking zones. This is an operator-issued parking record system; it is **not** an official government traffic challan integration.

## Technology
- Frontend: React 19 + Vite
- Backend: FastAPI + SQLAlchemy
- Database: SQLite for local evaluation; Supabase PostgreSQL for hosted deployment
- Authentication: JWT + Argon2 password hashing
- Documents: ReportLab PDF, QR code verification, CSV export
- Tests: Pytest + FastAPI TestClient

## Features in this build
- Organization signup; secure login; role-based admin endpoints (super admin/admin/officer/cashier)
- Organization-scoped records for zones, users, vehicles, violations, fine rules, challans, payments, disputes, evidence, notifications and audit logs
- Configurable campus/private/public parking zones and zone-specific fine rules
- Vehicle registry, violation catalogue and challan issuance
- Evidence image upload (JPG/PNG/WEBP, max 5 MB)
- Manual payment recording with amount validation and transaction reference for non-cash methods
- Dispute submission and admin review
- PDF challan, embedded QR, QR image and public reference verification endpoint
- Dashboard metrics from database, CSV export, reports, notifications, audit log
- Responsive React dashboard

## Local setup (Windows PowerShell)
### 1. Backend
```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```
Generate a secret (do not share it):
```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
Put the generated value in `.env` as `JWT_SECRET`. The default local database is SQLite and is created automatically. Start:
```powershell
uvicorn app.main:app --reload
```
API docs: http://localhost:8000/docs

### 2. Frontend (second terminal)
```powershell
cd frontend
npm install
```
Create `frontend/.env`:
```env
VITE_API_URL=http://localhost:8000
```
Start:
```powershell
npm run dev
```
Open http://localhost:5173. Create the first organization/admin account from the signup link.

## Supabase PostgreSQL
Create a Supabase project, copy its PostgreSQL connection string, and set `DATABASE_URL` in the Render backend environment. Use the SQLAlchemy psycopg URL form (`postgresql+psycopg://...`). Add a strong `JWT_SECRET`, `FRONTEND_ORIGINS` with the deployed frontend origin, and `TOKEN_MINUTES`. Keep credentials in environment variables; never commit `.env`.

## Render deployment
- Backend: create a Web Service rooted at `backend`; build command `pip install -r requirements.txt`; start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- Frontend: create a Static Site rooted at `frontend`; build command `npm install && npm run build`; publish directory `dist`; environment variable `VITE_API_URL=https://YOUR-BACKEND.onrender.com`.
- Backend environment: `DATABASE_URL`, `JWT_SECRET`, `FRONTEND_ORIGINS=https://YOUR-FRONTEND.onrender.com`.

## Database migrations
The app can create the initial tables automatically for the college starter workflow. To create a versioned Alembic migration for schema changes, from `backend` run `alembic revision --autogenerate -m "initial schema"` and then `alembic upgrade head`. Review generated migrations before applying them to a production database.

## Test
From `backend` with the virtual environment active:
```powershell
pytest -q
```
Tests cover health, registration/login, protected endpoints, zone/vehicle/violation/challan workflow, payment validation, QR-reference verification and input validation.

## Important production notes
- Online payment gateway settlement is intentionally not simulated. Current payment records are manual operator entries; connect a real gateway and verify signed webhooks before enabling online payments.
- Local uploads use the backend filesystem. For multi-instance/ephemeral hosting, configure durable object storage before production use.
- `Base.metadata.create_all()` is used for the college starter deployment. Before long-term production operation, add Alembic migrations and backups.
- Configure HTTPS, rate limiting, email verification/password reset, retention policy, secure object storage and independent security review before public commercial launch.
