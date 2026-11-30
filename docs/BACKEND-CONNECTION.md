# Connect the separate Django backend

This repository contains no Django payment package, models, migrations or host.
Run and publish the backend from its separate repository. The current frontend
expects the compatibility endpoints used by src/services and src/server.

Merge these values into the frontend environment; rebuild after changing public flags:

```dotenv
NEXT_PUBLIC_BACKEND_ENABLED=1
NEXT_PUBLIC_API_MODE=server
NEXT_PUBLIC_API_BASE_URL=/api
DJANGO_API_BASE_URL=https://your-backend.example/api
STAFF_APP_ORIGIN=https://your-frontend.example
```

For local development the private backend URL may use localhost/127.0.0.1 HTTP.
Keep DJANGO_API_BASE_URL server-only. Do not put database credentials, signing
keys or payment secrets in NEXT_PUBLIC variables.

Browser guest requests use the frontend's same-origin /api proxy and a private
X-Guest-Recovery credential. Staff server actions use Django sessions and CSRF.
The backend must provide /auth/csrf, /auth/login, /auth/logout, /auth/join and the
/staff endpoints used by the current frontend; simply exposing the original
/payments REST catalogue is insufficient. Cookie names are rim_rally_staff and
rim_rally_csrf. Configure the backend to trust the exact STAFF_APP_ORIGIN for CSRF,
and use HTTPS, secure cookies and persistent database storage in production.

Backend payment and booking operations must preserve server-calculated prices,
shared availability, ownership, staff permissions, expiry and idempotency.
Proof upload uses PNG/JPEG plus a transaction reference. Financial confirmation
comes from authorized staff review, not client inputs or proof upload alone.

Without a configured backend, enabled pages may report service errors at runtime.
To pause those workflows set NEXT_PUBLIC_BACKEND_ENABLED=0 and rebuild.

## Verify guest payment proofs after deployment

Set the environment values above in the Vercel project for the environment
being built. Use the public HTTPS address of the Django host, including
`/api`, for `DJANGO_API_BASE_URL`. A developer’s localhost address is usable
only when Next.js runs on that same machine. Build and deploy the updated
`main` commit after setting the public variables.

On a test booking, choose GCash or Maya and confirm the wallet mobile number,
or choose QRPh. Click **Show payment instructions**. In the Network panel:

1. `POST /api/payment-attempts` returns the chosen method and a pending
   attempt with `proofStatus: "not_submitted"`, payee, account and deadline.
2. The frontend loads the private QR at `/api/payment-attempts/<id>/qr`.
   Send a PNG/JPEG and transaction reference using the proof form.
3. `POST /api/payment-attempts/<id>/proof` returns the stored proof ID.
   Reloading the same browser tab retrieves `proofStatus: "submitted"` for
   that payment. The guest then waits for staff review.

Vercel’s default function request limit is 4.5 MB including multipart
overhead. A 4 MB image fits with room for form fields. To support the full
5 MB image limit on Vercel, configure the larger request-body allowance on
each Vercel function receiving the upload. See [Vercel request-body limits](https://vercel.com/docs/errors/function_payload_too_large).
