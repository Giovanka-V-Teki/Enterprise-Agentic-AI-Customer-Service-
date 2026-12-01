import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const adminSource = readFileSync(
  new URL('../src/pages/workspace/Admin.jsx', import.meta.url),
  'utf8',
)
const auditSource = readFileSync(
  new URL('../src/pages/workspace/Audit.jsx', import.meta.url),
  'utf8',
)
const routesSource = readFileSync(
  new URL('../src/routes.js', import.meta.url),
  'utf8',
)

test('admin workspace wires /admin route and loads secret-safe overview, tools, roles, and config', () => {
  assert.match(routesSource, /'\/admin': \{ title: 'System Administration', audience: 'admin', page: 'admin' \}/)
  assert.match(adminSource, /\/v1\/admin\/overview/)
  assert.match(adminSource, /\/v1\/admin\/tools/)
  assert.match(adminSource, /\/v1\/admin\/roles/)
  assert.match(adminSource, /\/v1\/admin\/config/)
  assert.match(adminSource, /RBAC-05/)
})

test('audit workspace loads recent events, verifies hash-chain, and passes required audit reason', () => {
  assert.match(auditSource, /\/v1\/audit\/recent/)
  assert.match(auditSource, /\/v1\/audit\/verify/)
  assert.match(auditSource, /\/v1\/audit\/trail\//)
  assert.match(auditSource, /reason:/)
})
