// T-0366 退回 9：把 models.dev 的 api.json 裁成能力卡用的快照（看图、附件、推理、调工具、上下文、输出上限、价格），
// 写进 catalog/models-dev.json（PiEv 随包一份，逐字节相同）。只读 api.json、只写给的那一个文件。
// 用法：node scripts/build_models_dev.mjs <api.json> catalog/models-dev.json <日期 YYYY-MM-DD>（api.json 自己下：curl -fsSL https://models.dev/api.json -o api.json）
import fs from 'node:fs'
const [api, outFile, day] = process.argv.slice(2)
if (!api || !outFile || !/^\d{4}-\d{2}-\d{2}$/.test(day || '')) { console.log('usage: node scripts/build_models_dev.mjs <api.json> <out.json> <YYYY-MM-DD>'); process.exit(2) }
const doc = JSON.parse(fs.readFileSync(api, 'utf8'))
const b = (v) => (v === true ? 1 : v === false ? 0 : null)
const n = (v) => (Number.isFinite(Number(v)) && v !== null && v !== '' ? Number(v) : null)
const rows = []
for (const [pid, p] of Object.entries(doc)) {
  if (!p || typeof p !== 'object' || !p.models || typeof p.models !== 'object') continue
  for (const [mid, m] of Object.entries(p.models)) {
    if (!m || typeof m !== 'object') continue
    const inp = m.modalities && Array.isArray(m.modalities.input) ? m.modalities.input : null
    const lim = m.limit || {}
    const cost = m.cost || null
    rows.push([`${pid}/${mid}`, [inp ? (inp.includes('image') ? 1 : 0) : null, b(m.attachment), b(m.reasoning), b(m.tool_call), n(lim.context) || null, n(lim.output) || null, cost ? n(cost.input) : null, cost ? n(cost.output) : null]])
  }
}
rows.sort((x, y) => (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : 0))
const head = {
  format: 1,
  note: 'models.dev 的模型能力快照，只留能力卡用的几项（PiEv T-0366 退回 9）。models 每个键是「models.dev 的服务商 id/模型 id」，值按 fields 的次序：1＝有、0＝没有、null＝models.dev 没写；context、output 是 token 数，cost_input、cost_output 是美元／百万 token。联网搜 models.dev 没有这一项，不在这里。',
  source: 'https://models.dev/api.json',
  license: 'MIT (Copyright (c) 2025 models.dev)',
  fetched: day,
  fields: ['image', 'attachment', 'reasoning', 'tool_call', 'context', 'output', 'cost_input', 'cost_output'],
}
let out = JSON.stringify(head, null, 1).replace(/\n}$/, ',\n "models": {\n')
out += rows.map(([k, v]) => `  ${JSON.stringify(k)}: ${JSON.stringify(v)}`).join(',\n') + '\n }\n}\n'
JSON.parse(out)
fs.writeFileSync(outFile, out)
console.log(`build_models_dev: OK (${rows.length} models, ${Object.keys(doc).length} providers, ${Buffer.byteLength(out)} bytes, fetched ${day})`)
