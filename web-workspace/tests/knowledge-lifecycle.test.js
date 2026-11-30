import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const kmSource = readFileSync(
  new URL('../src/pages/workspace/KnowledgeManager.jsx', import.meta.url),
  'utf8',
)

test('knowledge manager exposes document, article lifecycle, and retrieval test tabs', () => {
  assert.match(kmSource, /setWorkspaceTab\('documents'\)/)
  assert.match(kmSource, /setWorkspaceTab\('articles'\)/)
  assert.match(kmSource, /setWorkspaceTab\('retrieval'\)/)
})

test('knowledge manager supports article version transitions, document archive/restore, and retrieval simulation', () => {
  assert.match(kmSource, /role === 'knowledge_manager'/)
  assert.match(kmSource, /\/v1\/knowledge\/articles\$\{qs\}/)
  assert.match(kmSource, /\/versions\/\$\{encodeURIComponent\(versionId\)\}\/transition/)
  assert.match(kmSource, /\/documents\/\$\{encodeURIComponent\(documentId\)\}\/archive/)
  assert.match(kmSource, /\/documents\/\$\{encodeURIComponent\(documentId\)\}\/restore/)
  assert.match(kmSource, /\/v1\/knowledge\/search\?q=/)
  assert.match(kmSource, /audit_events/)
})
