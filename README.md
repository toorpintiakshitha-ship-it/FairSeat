# FairSeat — Fair Event Seat Booking

A Flask + PostgreSQL event booking application focused on inventory integrity.

## Run locally (Windows CMD)

```cmd
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python run.py
```

Open http://127.0.0.1:5000. Without DATABASE_URL, the app uses a local SQLite database for UI development. **Use PostgreSQL for the concurrency tests and deployment.**

## PostgreSQL

Create a PostgreSQL database named `fairseat`, then update DATABASE_URL in `.env`, for example:
`postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/fairseat`

## Important implementation note

FairSeat reserves inventory with one conditional database UPDATE:
`UPDATE event SET reserved_seats = reserved_seats + N WHERE id = ... AND capacity - reserved_seats >= N`.
The request succeeds only when exactly one row is updated. This is the key no-oversell primitive; do not replace it with a Python-only availability check.

The `reserved_seats` counter represents active holds plus confirmed bookings. Confirming a hold changes its state but does not change the counter. Expiring/cancelling an active hold or cancelling a confirmed booking decrements the counter exactly once.

## Deploy

Push to GitHub, create a Render Blueprint from `render.yaml`, and verify the service's DATABASE_URL points to the provisioned PostgreSQL database. Set a strong SECRET_KEY. Test the public URL after deployment.

## Before submission

- Run concurrency and expiry tests against PostgreSQL, not SQLite.
- Add migrations for schema changes.
- Verify ownership checks and idempotency with independent user accounts.
- Keep secrets out of Git.
- Record genuine AI prompt corrections in PROMPTS.md and link real commits.
