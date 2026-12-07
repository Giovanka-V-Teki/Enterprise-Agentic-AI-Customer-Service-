const passthroughHeaders = [
  'content-type',
  'authorization',
  'x-guest-session',
  'idempotency-key',
  'x-idempotency-key',
  'x-email-adapter-key',
  'x-correlation-id',
]

async function readRawBody(req) {
  if (Buffer.isBuffer(req.body)) return req.body
  if (typeof req.body === 'string') return Buffer.from(req.body)
  if (req.body && typeof req.body === 'object') return Buffer.from(JSON.stringify(req.body))
  const chunks = []
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk))
  }
  return chunks.length ? Buffer.concat(chunks) : undefined
}

export default async function handler(req, res) {
  const apiOrigin = process.env.API_ORIGIN?.replace(/\/$/, '')
  const apiBasicAuth = process.env.API_BASIC_AUTH

  if (!apiOrigin) {
    res.status(503).json({
      error_code: 'API_NOT_CONFIGURED',
      message: 'API backend belum dikonfigurasi untuk deployment ini.',
    })
    return
  }

  let origin
  try {
    origin = new URL(apiOrigin)
  } catch {
    res.status(503).json({ error_code: 'API_ORIGIN_INVALID', message: 'Origin API belum valid.' })
    return
  }
  if (origin.protocol !== 'https:' || origin.username || origin.password || origin.pathname !== '/' || origin.search || origin.hash) {
    res.status(503).json({ error_code: 'API_ORIGIN_INVALID', message: 'API_ORIGIN harus berupa origin HTTPS.' })
    return
  }

  const incoming = new URL(req.url, 'http://vercel.local')
  const apiPath = incoming.searchParams.get('path')
  if (!apiPath || !apiPath.startsWith('/') || apiPath.startsWith('//')) {
    res.status(400).json({ error_code: 'INVALID_API_PATH', message: 'Path API tidak valid.' })
    return
  }
  const allowedPath = ['/healthz', '/readyz'].includes(apiPath)
    || ['/api/v1', '/v1', '/internal'].some((prefix) => apiPath === prefix || apiPath.startsWith(`${prefix}/`))
  if (!allowedPath) {
    res.status(404).json({ error_code: 'API_PATH_NOT_ALLOWED', message: 'Rute API tidak diizinkan.' })
    return
  }
  if (!['GET', 'HEAD', 'POST', 'PUT', 'PATCH', 'DELETE'].includes(req.method)) {
    res.status(405).json({ error_code: 'METHOD_NOT_ALLOWED', message: 'Metode HTTP tidak diizinkan.' })
    return
  }

  const upstreamQuery = new URLSearchParams(incoming.searchParams)
  upstreamQuery.delete('path')
  const query = upstreamQuery.toString()
  const headers = new Headers()
  for (const name of passthroughHeaders) {
    const value = req.headers[name]
    if (typeof value === 'string') headers.set(name, value)
  }
  // Never overwrite a user's Bearer JWT; apply optional Basic Auth only when configured and no Authorization header is present.
  if (apiBasicAuth && !headers.has('authorization')) {
    headers.set('authorization', `Basic ${Buffer.from(apiBasicAuth).toString('base64')}`)
  }

  let body
  if (!['GET', 'HEAD'].includes(req.method)) {
    body = await readRawBody(req)
  }

  try {
    const upstream = await fetch(`${origin.origin}${apiPath}${query ? `?${query}` : ''}`, {
      method: req.method,
      headers,
      body,
      redirect: 'manual',
    })
    for (const h of ['content-type', 'content-disposition', 'x-correlation-id', 'x-evidence-sha256', 'x-content-type-options']) {
      const val = upstream.headers.get(h)
      if (val) res.setHeader(h, val)
    }
    res.setHeader('cache-control', 'no-store')
    res.status(upstream.status).send(Buffer.from(await upstream.arrayBuffer()))
  } catch {
    res.status(502).json({
      error_code: 'API_UNAVAILABLE',
      message: 'API backend tidak dapat dijangkau.',
    })
  }
}
