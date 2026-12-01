import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const analyticsSource = readFileSync(
  new URL('../src/pages/workspace/Analytics.jsx', import.meta.url),
  'utf8',
)

test('management dashboard loads unified overview with time-window filter and definitions', () => {
  assert.match(analyticsSource, /\/v1\/analytics\/overview/)
  assert.match(analyticsSource, /metric_definitions/)
  assert.match(analyticsSource, /7 Hari Terakhir/)
  assert.match(analyticsSource, /30 Hari Terakhir/)
  assert.match(analyticsSource, /Penanganan Mandiri AI/)
})

test('management dashboard supports filter-matched CSV exports without raw JSON dumps', () => {
  assert.match(analyticsSource, /\/v1\/analytics\/export\.csv/)
  assert.match(analyticsSource, /exportCsv\('cases'\)/)
  assert.match(analyticsSource, /exportCsv\('handoffs'\)/)
  assert.match(analyticsSource, /exportCsv\('conversations'\)/)
  assert.match(analyticsSource, /exportCsv\('summary'\)/)
  assert.doesNotMatch(analyticsSource, /<Json /)
})
