# Unit 15 — Durable Integrations, Storage, and Background Workers

## Objective
Replace fragile/stubbed outbox, notification, and worker trigger paths with durable, idempotent, observable persistence and background worker execution so that no integration returns a fake-success response, retries converge cleanly to `DEAD_LETTER`, credentials remain server-only, and operational state is observable via API and UI.

## Scope
1. **Durable Persistence (`app/modules/models.py`)**:
   - `NotificationDeliveryRow` (`notification_delivery`): `notification_id`, `tenant_id`, `idempotency_key` (unique per tenant), `channel`, `target`, `subject`, `body`, `state` (`SENT`, `FAILED`, `UNSUPPORTED_CHANNEL`), `provider`, `attempts`, `last_error`, `created_at`, `sent_at`.
   - `WorkerRunRow` (`worker_run`): `run_id`, `tenant_id`, `worker_name` (`sla_tick`, `outbox_drain`), `status` (`OK`, `FAILED`), `correlation_id`, `summary` (JSON), `error_message`, `started_at`, `finished_at`.
2. **Idempotent Outbox & Dead-Letter Queue (`app/modules/outbox.py`)**:
   - Idempotent `enqueue()` checks existing `(object_type, object_id, operation)` row before inserting so retries never duplicate outbox rows.
   - `drain()` enforces `MAX_ATTEMPTS = 5`, transitions exhausted rows to `DEAD_LETTER` with `last_error` and `crm.outbox_dead_letter` audit event, and fixes audit `tenant_id` propagation (removing hardcoded `"TNT-TEST"`).
   - `requeue_dead_letters(db, tenant_id, corr)` resets `DEAD_LETTER` rows back to `PENDING` with `attempts = 0` and emits `crm.outbox_requeued`.
3. **Truthful Notification Delivery (`app/modules/notification_service.py`)**:
   - Server-only SMTP settings (`EMAIL_SMTP_HOST`, `EMAIL_SMTP_PORT`, `EMAIL_FROM`).
   - Idempotent by `(tenant_id, idempotency_key)` when `idempotency_key` is provided.
   - `REGISTERED_EMAIL` delivers over real SMTP (Mailpit in dev); SMTP errors are persisted honestly as `FAILED` (HTTP 502 / truthful payload, never fake-success).
   - Channels without configured providers (`REGISTERED_SMS`, `REGISTERED_PUSH`, `REGISTERED_WHATSAPP`) persist as `UNSUPPORTED_CHANNEL` with clear reason (never fake-success).
4. **Observable Background Worker Runner (`app/modules/worker_runner.py`)**:
   - Executes durable `run_sla_cycle`, `run_outbox_cycle`, and `run_all_cycles`, logging every run in `worker_run`.
   - Supports standalone CLI mode (`python -m app.modules.worker_runner --once` or `--loop --interval 60`) and API observability (`GET /internal/workers/status`, `POST /internal/workers/run`, `POST /internal/outbox-requeue`).
5. **Frontend (`web-workspace/src/pages/workspace/SLA.jsx`)**:
   - Displays `Dead-Letter` count in Outbox summary, **Coba Ulang Dead-Letter** button, **Jalankan Semua Worker** button, and a clean **Riwayat Eksekusi Worker** table.

## Verification
- Backend tests (`tests/test_unit15_durable_workers.py`): idempotent outbox enqueue, dead-letter transition after `MAX_ATTEMPTS` + requeue recovery, truthful notification delivery (`FAILED` when SMTP down, `UNSUPPORTED_CHANNEL` for unconfigured channels, idempotent replay), and durable worker run logging via `/internal/workers/run` & `/internal/workers/status`.
- Core regression tests: `tests/test_sla_outbox.py`, `tests/test_agent_graph.py`, `tests/test_customer_complaints.py`.
- Frontend build (`npm --prefix web-workspace run build`) and workspace tests (`web-workspace/tests/durable-workers.test.js` + full suite).
