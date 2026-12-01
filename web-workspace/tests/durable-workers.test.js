import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const slaSource = readFileSync(
  new URL('../src/pages/workspace/SLA.jsx', import.meta.url),
  'utf8',
)

test('sla workspace exposes dead-letter status, requeue action, and worker execution history', () => {
  assert.match(slaSource, /\/internal\/outbox-status/)
  assert.match(slaSource, /\/internal\/outbox-requeue/)
  assert.match(slaSource, /\/internal\/workers\/status/)
  assert.match(slaSource, /\/internal\/workers\/run/)
  assert.match(slaSource, /Outbox Dead-Letter/)
  assert.match(slaSource, /Riwayat Eksekusi Background Worker/)
})
