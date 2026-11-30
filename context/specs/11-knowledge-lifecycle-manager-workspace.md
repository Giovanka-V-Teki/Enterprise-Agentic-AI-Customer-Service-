# Unit 11 — Knowledge Lifecycle & Manager Workspace

## Objective

Complete the Unit 11 knowledge management lifecycle on top of the verified Staff Knowledge Workspace access slice (`context/specs/11-knowledge-staff-workspace-access.md`): immutable article versioning, strict `DRAFT` → `IN_REVIEW` → `PUBLISHED` / `ARCHIVED` state transitions, document archive/restore lifecycle with truthful indexing checks, tenant-scoped audit provenance, and an interactive Retrieval & Citation Provenance test console.

## Lifecycle Contracts

### 1. Knowledge Articles & Immutable Versions (`FR-KM-001..009`, `BR-KM-01`)

- **Allowed version statuses:** `DRAFT`, `IN_REVIEW`, `PUBLISHED`, `ARCHIVED`.
- **Allowed state transitions (`POST /v1/knowledge/articles/{article_id}/versions/{version_id}/transition`):**
  - `DRAFT` → `IN_REVIEW` (submit for review)
  - `IN_REVIEW` → `DRAFT` (return to draft for revision)
  - `IN_REVIEW` → `PUBLISHED` (publish — requires `expires_at > now`, activates `article.current_version_id`, updates `article.status = "PUBLISHED"`, and archives any previously `PUBLISHED` version of the same article)
  - `DRAFT` | `IN_REVIEW` | `PUBLISHED` → `ARCHIVED` (archive — if archiving the active `current_version_id`, sets `article.status = "ARCHIVED"` so it is immediately excluded from retrieval)
  - All other transitions fail closed with `409 E_INVALID_TRANSITION` (`KM.INVALID_TRANSITION`).
- **Immutable version creation (`POST /v1/knowledge/articles/{article_id}/versions`):**
  - Creates a new `DRAFT` version (`version_no = max + 1`, requiring non-empty `body` and `expires_at`).
  - Does not overwrite prior versions or unpublish the currently active version until the new version is reviewed and published.
- **Backward compatibility:** `POST /v1/knowledge/articles` accepts optional `status` (`"DRAFT"` or `"PUBLISHED"`, defaulting to `"PUBLISHED"` for existing callers/tests).

### 2. Uploaded Documents Archive / Restore Lifecycle

- Preserves existing upload, extraction, chunking, edit, replace, retry, and delete flows (`ready`, `pending`, `processing`, `failed`).
- `POST /v1/knowledge/documents/{document_id}/archive` transitions a non-processing document to `status = "archived"`, immediately excluding its chunks from `search` / `search_chunks` while keeping metadata and audit history.
- `POST /v1/knowledge/documents/{document_id}/restore` restores an archived document back to `status = "ready"` **only** when indexed chunks actually exist (`chunk_count > 0`); otherwise fails with `409 E_CONFLICT` (`KM.NOT_INDEXED`).

### 3. Role Separation & Tenant Isolation

- Article authoring, version creation, and lifecycle transitions require `knowledge.write` (`knowledge_manager`).
- Document upload, edit, replace, retry, delete, archive, and restore require `require_human_perm("knowledge.document.ingest")` (7 human staff roles).
- Read/list/detail/search require `knowledge.read`; `customer` has no knowledge-management access and cannot simulate `audience=internal` search.
- All queries and audit emissions (`knowledge.retrieved`, `knowledge.gap_detected`, `knowledge.article_*`, `knowledge.version_*`, `knowledge.document_*`) use the verified principal's `tenant_id`.

### 4. Retrieval Architecture Boundary

- Retains the approved deterministic lexical retrieval path (`search` / `search_chunks`); pgvector and embedding models remain deferred pending TRD approval.
- `GET /v1/knowledge/search` returns `results`, `zero_result`, and `citations` referencing exact `article_id`+`version_id` or `document_id`+`version_no`+`chunk-{index}`.
- Optional `audience=customer|internal` query parameter lets staff test customer-visible vs internal retrieval without weakening customer isolation.

## Verification

- Backend tests: `tests/test_unit11_knowledge_lifecycle.py`, `tests/test_knowledge_documents.py`, `tests/test_agent_graph.py`, `tests/test_customer_complaints.py`, `tests/test_a_skeleton.py`, `tests/test_security_auth.py`.
- Frontend tests & build: `web-workspace/tests/knowledge-lifecycle.test.js`, `npm run test:workspace`, and `npm run build`.
