# Unit 18 — Email Channel and Canonical Conversation Envelope

## Objective

Add an email adapter that uses the existing conversation database and LangGraph turn runner, supports Mailpit SMTP delivery, and presents email threads and a simulator in the existing staff workspace.

## Decisions and boundaries

- Keep the current FastAPI/SQLAlchemy 2 and React/Vite modular monolith. The SPA currently uses JSX and project CSS; this unit follows those established conventions rather than adding an unused TypeScript/Tailwind toolchain.
- Use `/api/v1/channels/email/...` as requested while preserving existing `/v1` APIs.
- Inbound simulator calls require a verified human bearer principal with `conversation.write`. Provider webhooks may instead use a constant-time checked server-side `EMAIL_ADAPTER_KEY`; do not trust sender-supplied customer IDs or assurance.
- Store verified email-to-customer bindings in a tenant-scoped `channel_identity_bindings` table. Unknown senders remain anonymous. A conversation token is accepted only if tenant and bound-owner checks pass; it never upgrades session assurance.
- Each email conversation has its own `EMAIL` `ChannelSessionRow`. A verified binding establishes at most AL1 for that email session. The existing LangGraph is invoked for each accepted inbound message. If it reports step-up required, persist and send the request through email; do not execute the protected action.
- SMTP is configurable and defaults to local Mailpit (`mailpit:1025` in Compose; `localhost:1025` from host). Delivery failures are surfaced, never reported as sent.
- Persist attachment metadata only in the canonical envelope. File quarantine/scanning/storage and authenticated attachment download remain out of scope until a storage/scanner contract is approved; never pass attachments to the LLM.
- OTP challenge and verification use an email-session-bound challenge, deliver the secret only through configured SMTP, expire after five minutes, and cap attempts. Do not expose OTP in API responses or logs.
- Add a role-protected staff page and preserve the customer, complaint, tracking, and LangGraph flows.

## Acceptance

- Typed envelopes normalize email inbound data; provider-message replays are idempotent.
- Bound senders map to the mapped customer; unknown senders receive AL0 sessions. `[CONV-{conversation_id}]` resumes only a safe matching conversation.
- Email assurance remains isolated from other channel sessions. Sensitive requests return `requires_step_up`; OTP is session-bound.
- Replies are sent over SMTP with a conversation subject token, and failed delivery is visible as failed.
- Staff can inspect thread timeline/metadata/attachments and submit simulator emails; UI links to Mailpit.
- Existing LangGraph, customer complaint and SLA regressions remain intact.
