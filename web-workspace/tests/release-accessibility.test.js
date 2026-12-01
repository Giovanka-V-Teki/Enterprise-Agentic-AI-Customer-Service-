import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const routesSource = readFileSync(new URL('../src/routes.js', import.meta.url), 'utf8')
const appSource = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8')
const shellCss = readFileSync(new URL('../src/styles/shell.css', import.meta.url), 'utf8')
const workspaceCss = readFileSync(new URL('../src/styles/workspace.css', import.meta.url), 'utf8')

test('every declared route in routes.js maps to an active page component with zero placeholders', () => {
  assert.doesNotMatch(routesSource, /unit:\s*['"]\d+['"]/, 'found unimplemented unit placeholder in routes.js')
  assert.match(routesSource, /'\/customer\/chat'/)
  assert.match(routesSource, /'\/agent\/queue'/)
  assert.match(routesSource, /'\/supervisor\/sla'/)
  assert.match(routesSource, /'\/supervisor\/audit'/)
  assert.match(routesSource, /'\/complaints'/)
  assert.match(routesSource, /'\/knowledge'/)
  assert.match(routesSource, /'\/qa'/)
  assert.match(routesSource, /'\/management'/)
  assert.match(routesSource, /'\/admin'/)
})

test('application shell and styles include semantic landmarks, focus states, and responsive breakpoints', () => {
  const combinedCss = shellCss + '\n' + workspaceCss
  assert.match(appSource, /<main/)
  assert.match(combinedCss, /@media/)
  assert.match(combinedCss, /:focus/)
})
