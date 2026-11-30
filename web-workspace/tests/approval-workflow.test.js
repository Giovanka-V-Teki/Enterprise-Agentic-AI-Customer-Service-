import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const approvalsSource = readFileSync(
  new URL('../src/pages/workspace/Approvals.jsx', import.meta.url),
  'utf8',
)

test('approvals workbench exposes immutable hash, expiry, risk, execution status, and audit timeline', () => {
  assert.match(approvalsSource, /det\.arguments_hash/)
  assert.match(approvalsSource, /det\.arguments_snapshot/)
  assert.match(approvalsSource, /det\.expires_at|formatExpiry/)
  assert.match(approvalsSource, /det\.risk_class/)
  assert.match(approvalsSource, /det\.execution_status/)
  assert.match(approvalsSource, /det\.audit_events/)
})

test('approvals workbench guards against self-approval and separates granted state from execution', () => {
  assert.match(approvalsSource, /det\.requested_by === currentActorId/)
  assert.match(approvalsSource, /Komentar keputusan wajib diisi/)
  assert.match(approvalsSource, /aksi belum dieksekusi/)
  assert.match(approvalsSource, /\/execute`/)
  assert.match(approvalsSource, /expected_arguments_hash: det\.arguments_hash/)
  assert.match(approvalsSource, /crypto\.subtle\.digest\('SHA-256'/)
})
