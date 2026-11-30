import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const qaSource = readFileSync(
  new URL('../src/pages/workspace/QA.jsx', import.meta.url),
  'utf8',
)

test('qa workbench loads summary with definitions, queue, source evidence, reviews, and findings', () => {
  assert.match(qaSource, /\/v1\/qa\/summary/)
  assert.match(qaSource, /\/v1\/qa\/queue/)
  assert.match(qaSource, /\/v1\/qa\/items\/\$\{encodeURIComponent\(caseId\)\}\/evidence/)
  assert.match(qaSource, /\/v1\/qa\/reviews/)
  assert.match(qaSource, /\/v1\/qa\/findings/)
  assert.match(qaSource, /sum\.definitions\.source/)
})

test('qa workbench links cited source message IDs into review provenance and supports finding status updates', () => {
  assert.match(qaSource, /evidence_refs: \{ message_ids: citedMessageIds/)
  assert.match(qaSource, /method: 'PATCH'/)
  assert.match(qaSource, /Tarik Sampel \(BR-QA-01\)/)
})
