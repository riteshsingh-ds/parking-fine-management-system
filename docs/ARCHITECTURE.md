# Architecture overview

```text
React/Vite browser client
       | Bearer JWT + JSON / multipart
       v
FastAPI REST API (Render Web Service)
       | SQLAlchemy ORM
       v
Supabase PostgreSQL (hosted) / SQLite (local evaluation)

Evidence: backend/app/uploads (local only; replace with durable object storage for hosted multi-instance use)
PDF/QR/CSV: generated server-side on request
```

## Tenant boundary
Every operational table stores `org_id`. Authenticated queries filter by the signed-in user's `org_id`; record lookup helpers reject cross-organization IDs. New organizations receive a `super_admin`. Only `super_admin`/`admin` can manage zones, rules, staff and disputes; only `super_admin`/`admin`/`cashier` can record payments.

## Core entities
`organizations`, `users`, `zones`, `vehicles`, `violations`, `fine_rules`, `challans`, `evidence`, `payments`, `disputes`, `notifications`, `audit_logs`.

## External integration boundary
A payment status is marked paid only when an authorized operator records a validated manual transaction in this version. No pretend payment gateway is present. A real gateway requires server-side order creation, signed webhook verification, idempotency, reconciliation and secrets. SMS/email delivery requires a configured provider. QR verification currently verifies the challan reference against the application database; it is not a government portal lookup.
