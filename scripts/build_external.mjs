#!/usr/bin/env node
/* Weekly snapshots of the outside catalogs the PiEv market lists (T-0364 in the PiEv repo):
 *
 *   pi/packages.json   Pi's package catalog (pi.dev/packages = npm packages with the `pi-package` keyword):
 *                      the 300 with the most downloads last month; what each package carries (extensions, skills,
 *                      themes, prompts) from its package.json `pi` key; public fields only.
 *   mcp/registry.json  The official MCP Registry, slimmed: servers PiEv can install as they are (an https remote,
 *                      or an npm / PyPI package with a version), remote ones first, then ones with an icon, then by
 *                      name; at most 1500 (the whole registry, 90,000+ servers, is too much for the app to load;
 *                      PiEv searches the rest live). Read from this repo's mirror (mcp/servers/*.json) when it is
 *                      checked out, otherwise from the mirror's raw files on GitHub.
 *
 * Both carry a `category` from catalog/categories.json (the same rules run in PiEv for live results).
 * skills.sh is not here: its API needs a Vercel OIDC token (skills.sh/docs/api), which this repo does not have.
 *
 *   node scripts/build_external.mjs            # both
 *   node scripts/build_external.mjs pi         # one of them
 *
 * Node 20+ (global fetch). No dependencies. Exit 1 when a source could not be read (that file is not written).
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const UA = { 'User-Agent': 'agent-catalog-external (+https://github.com/lannerk/agent-catalog)', Accept: 'application/json' }
const TODAY = new Date().toISOString().slice(0, 10)
const CATS = JSON.parse(fs.readFileSync(path.join(ROOT, 'catalog/categories.json'), 'utf8'))
const PI_TOP = 300
const MCP_MAX = 1500

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
async function getJson (url, tries = 3) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(url, { headers: UA })
      if (r.status === 404) return null
      if (r.ok) return await r.json()
      if (r.status === 429) await sleep(5000 * (i + 1))
    } catch { await sleep(1000 * (i + 1)) }
  }
  throw new Error(`could not read ${url}`)
}

/** Same rule table as PiEv's lib/marketExternal.js `categoryOf`. */
export function categoryOf (kind, item) {
  const pin = CATS.pins && CATS.pins[`${kind}:${item.name}`]
  if (pin) return pin
  const text = ` ${[item.name, item.title, item.description, ...(item.keywords || [])].filter(Boolean).join(' ').toLowerCase().replace(/[^a-z0-9+#]+/g, ' ')} `
  let best = 'other', score = 0
  for (const cat of CATS.order) {
    const words = CATS.rules[cat] || []
    const n = words.filter((w) => text.includes(` ${w} `)).length
    if (n > score) { best = cat; score = n }
  }
  return best
}

const write = (rel, doc) => { fs.mkdirSync(path.dirname(path.join(ROOT, rel)), { recursive: true }); fs.writeFileSync(path.join(ROOT, rel), JSON.stringify(doc, null, 1) + '\n'); console.log(`wrote ${rel}: ${doc.items.length} items`) }
const str = (v, n = 300) => (typeof v === 'string' ? v.trim().slice(0, n) : '')

async function pi () {
  const seen = new Map()
  for (let from = 0; from < 2000; from += 250) {
    const r = await getJson(`https://registry.npmjs.org/-/v1/search?text=keywords:pi-package&size=250&from=${from}`)
    const objs = (r && r.objects) || []
    for (const o of objs) if (o.package && o.package.name && !seen.has(o.package.name)) seen.set(o.package.name, o)
    if (objs.length < 250) break
  }
  const rows = [...seen.values()]
  for (const o of rows) {
    if (!(o.downloads && typeof o.downloads.monthly === 'number')) {
      const d = await getJson(`https://api.npmjs.org/downloads/point/last-month/${o.package.name}`).catch(() => null)
      o.downloads = { monthly: (d && d.downloads) || 0 }
    }
  }
  rows.sort((a, b) => b.downloads.monthly - a.downloads.monthly || a.package.name.localeCompare(b.package.name))
  const items = []
  for (const o of rows.slice(0, PI_TOP)) {
    const p = o.package
    const m = await getJson(`https://registry.npmjs.org/${p.name.replace('/', '%2F')}/${encodeURIComponent(p.version)}`).catch(() => null)
    const piKey = m && m.pi && typeof m.pi === 'object' ? m.pi : null
    const has = (k) => (piKey ? (Array.isArray(piKey[k]) ? piKey[k].length > 0 : !!piKey[k]) : null)
    const carries = piKey ? ['extensions', 'skills', 'themes', 'prompts'].filter(has) : []
    const repo = (p.links && p.links.repository) || (m && m.repository && (m.repository.url || m.repository)) || ''
    const item = {
      name: p.name, version: p.version, description: str(p.description), keywords: (p.keywords || []).filter((k) => typeof k === 'string').slice(0, 12),
      monthly: o.downloads.monthly, carries, publisher: str((p.publisher && p.publisher.username) || (m && m.author && (m.author.name || m.author)), 80),
      repository: str(typeof repo === 'string' ? repo.replace(/^git\+/, '').replace(/\.git$/, '') : '', 200), homepage: str((p.links && p.links.homepage) || '', 200), license: str(m && m.license, 40),
    }
    /* what kind of card: carries extensions (or no `pi` key: Pi then loads the conventional folders, extensions first) → plugin; only skills → skill; only themes/prompts → not listed (terminal colours and prompts are not PiEv cards) */
    item.kind = !piKey || carries.includes('extensions') ? 'plugin' : carries.includes('skills') ? 'skill' : ''
    if (!item.kind) continue
    item.category = categoryOf(item.kind, item)
    items.push(item)
  }
  write('pi/packages.json', { format: 1, updated: TODAY, source: 'https://www.npmjs.com/search?q=keywords:pi-package', count_seen: rows.length, items })
}

async function mcpShards () {
  const local = path.join(ROOT, 'mcp/servers')
  const out = []
  for (const h of '0123456789abcdef') {
    const f = path.join(local, `${h}.json`)
    let text = fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null
    if (text == null) {
      for (const u of [`https://raw.githubusercontent.com/lannerk/agent-catalog/main/mcp/servers/${h}.json`, `https://cdn.jsdelivr.net/gh/lannerk/agent-catalog@main/mcp/servers/${h}.json`]) {
        for (let i = 0; i < 3 && text == null; i++) { try { const r = await fetch(u, { headers: UA }); if (r.ok) text = await r.text(); else await sleep(2000) } catch { await sleep(2000 * (i + 1)) } }
        if (text != null) break
      }
      if (text == null) throw new Error(`mirror shard ${h} could not be read`)
    }
    /* sync_mcp.py writes {"schema":1,"shard":…,"servers":[ then one server per line; read it whole, fall back to line by line */
    let got = null
    try { const d = JSON.parse(text); got = Array.isArray(d) ? d : (d && Array.isArray(d.servers) ? d.servers : null) } catch { got = null }
    if (!got) { got = []; for (const line of text.split('\n')) { const t = line.trim().replace(/,$/, ''); if (t.startsWith('{"server"')) { try { got.push(JSON.parse(t)) } catch { /* a broken line */ } } } }
    out.push(...got)
  }
  return out
}

function slimServer (rec) {
  const s = rec && (rec.server || rec)
  if (!s || typeof s.name !== 'string' || (rec.status && rec.status !== 'active')) return null
  const remote = (s.remotes || []).find((r) => r && /^https:\/\//.test(r.url || '') && ['streamable-http', 'sse'].includes(r.type) && !/\{/.test(r.url))
  const pkg = (s.packages || []).find((p) => p && ['npm', 'pypi'].includes(p.registryType) && p.identifier && p.version && (!p.transport || p.transport.type === 'stdio'))
  if (!remote && !pkg) return null
  const env = (pkg && pkg.environmentVariables || []).filter((e) => e && /^[A-Z_][A-Z0-9_]*$/.test(e.name || '')).slice(0, 12).map((e) => ({ name: e.name, required: !!e.isRequired, secret: !!e.isSecret, description: str(e.description, 160) }))
  const headers = (remote && remote.headers || []).filter((h) => h && h.name).slice(0, 6).map((h) => ({ name: str(h.name, 60), required: !!h.isRequired, secret: !!h.isSecret, description: str(h.description, 160) }))
  const icon = (s.icons || []).find((i) => i && /^https:\/\//.test(i.src || ''))
  return {
    name: s.name, title: str(s.title, 60), description: str(s.description), version: str(s.version, 40),
    repository: str(s.repository && s.repository.url, 200), website: str(s.websiteUrl, 200), icon: icon ? str(icon.src, 300) : '',
    ...(remote ? { remote: { type: remote.type, url: remote.url, headers } } : {}),
    ...(pkg ? { package: { type: pkg.registryType, id: pkg.identifier, version: pkg.version, env } } : {}),
  }
}

async function mcp () {
  const all = (await mcpShards()).map(slimServer).filter(Boolean)
  const byName = new Map(); for (const x of all) byName.set(x.name, x)
  const items = [...byName.values()]
  items.sort((a, b) => (b.remote ? 1 : 0) - (a.remote ? 1 : 0) || (b.icon ? 1 : 0) - (a.icon ? 1 : 0) || a.name.localeCompare(b.name))
  const top = items.slice(0, MCP_MAX)
  for (const x of top) x.category = categoryOf('mcp', x)
  write('mcp/registry.json', { format: 1, updated: TODAY, source: 'https://registry.modelcontextprotocol.io', installable: items.length, items: top })
}

const want = process.argv.slice(2)
let bad = 0
for (const [k, fn] of [['pi', pi], ['mcp', mcp]]) {
  if (want.length && !want.includes(k)) continue
  try { await fn() } catch (e) { bad = 1; console.error(`${k}: ${e.message}`) }
}
process.exit(bad)
