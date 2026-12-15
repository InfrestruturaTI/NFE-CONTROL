// Carrega no Supabase as notas do backup compactado, já no formato enxuto (migração 007).
//   node scripts/carregar-banco.mjs <pasta do backup-compactado>
// Antes: rode no SQL Editor do projeto os arquivos de supabase/ na ordem (schema, 002 a 008).
// A chave secret é pedida na tela e não é gravada. Pode ser interrompido e rodado de novo: nada é duplicado nem apagado.
import { createClient } from '@supabase/supabase-js'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import readline from 'node:readline'
import zlib from 'node:zlib'
import { abrirBloco } from './arquivo-xml.mjs'
import { armazem, pacotesDe } from './armazem-supabase.mjs'

const LOTE = 1000, PARALELO = 2
const PULAR = Number((process.argv.find(a => a.startsWith('--pular=')) || '').slice(8)) || 0   // notas do início do backup que já foram enviadas
const fmt = n => n.toLocaleString('pt-BR'), dir = process.argv[2]
if (!dir || !fs.existsSync(path.join(dir, 'notas.ndjson.br'))) { console.error('Uso: node scripts/carregar-banco.mjs <pasta com notas.ndjson.br>'); process.exit(1) }
const env = Object.fromEntries(fs.readFileSync(new URL('../painel-app/.env.local', import.meta.url), 'utf8').split(/\r?\n/).filter(l => /^VITE_/.test(l)).map(l => [l.slice(0, l.indexOf('=')).trim(), l.slice(l.indexOf('=') + 1).trim().replace(/^"|"$/g, '')]))

function perguntar(texto) {
  return new Promise(res => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: true })
    rl._writeToOutput = s => rl.output.write(s.includes(texto) ? s : '*'.repeat(s.length ? 1 : 0))
    rl.question(texto, r => { rl.close(); process.stdout.write('\n'); res(r.trim()) })
  })
}
const lento = m => /statement timeout|canceling statement/i.test(m)
const tentar = async (nome, f) => {
  for (let t = 1; ; t++) {
    const { data, error } = await f()
    if (!error) return data
    if (t === 4 || lento(error.message) || /bloqueada|formato inválido|sem perda|api key|JWT|could not find/i.test(error.message)) throw new Error(nome + ': ' + error.message)
    await new Promise(r => setTimeout(r, 3000 * t))
  }
}

try {
  if (process.env.SUPABASE_URL) env.VITE_SUPABASE_URL = process.env.SUPABASE_URL
  console.log('\nBanco de destino: ' + env.VITE_SUPABASE_URL)
  const secret = process.env.SUPABASE_SECRET_KEY || await perguntar('Secret key desse projeto (sb_secret_...): ')
  const c = createClient(env.VITE_SUPABASE_URL, secret, { auth: { persistSession: false, autoRefreshToken: false } })
  const mb = e => Math.round(e.usado / 1048576) + ' MB'
  const antes = await tentar('A migração 007 foi aplicada?', () => c.rpc('nfce_espaco'))
  console.log('Espaço usado agora: ' + mb(antes))

  if (!process.argv.includes('--so-xml')) {
  // notas que já estavam nesse banco, no formato antigo
  for (let ultima = '', n = 0, max = LOTE; ;) {
    let r
    try { r = await tentar('converter', () => c.rpc('nfce_converter', { p_max: max, p_depois: ultima })) }
    catch (e) { if (lento(e.message) && max > 50) { max = Math.ceil(max / 2); continue } throw e }
    if (!r.lidas) break
    ultima = r.ultima; process.stdout.write(`\rConvertendo as que já estavam no banco: ${fmt(n += r.lidas)}   `)
  }

  const ler = f => JSON.parse(zlib.brotliDecompressSync(fs.readFileSync(path.join(dir, f))))
  const { canceladas, lojas, total } = ler('outros.json.br')
  if (canceladas.length) await tentar('canceladas', () => c.from('nfce_canceladas').upsert(canceladas, { onConflict: 'chave', ignoreDuplicates: true }))
  if (lojas.length) await tentar('lojas', () => c.from('nfce_lojas').upsert(lojas.map(l => ({ ...l, atualizado_por: null })), { onConflict: 'cnpj', ignoreDuplicates: true }))

  // se o banco estourar o tempo limite, divide o lote ao meio e tenta de novo
  const importar = async (l, t = 1) => {
    try { return await tentar('notas', () => c.rpc('nfce_importar', { p: l })) }
    catch (e) { if (!lento(e.message) || t > 15) throw e }
    await new Promise(r => setTimeout(r, Math.min(5000 * t, 60000)))   // banco sobrecarregado: dá um tempo antes de insistir
    if (l.length < 100) return importar(l, t + 1)
    const m = Math.ceil(l.length / 2)
    return await importar(l.slice(0, m), t + 1) + await importar(l.slice(m), t + 1)
  }
  let lidas = 0, novas = 0, fim = false, lote = []
  const linhas = readline.createInterface({ input: fs.createReadStream(path.join(dir, 'notas.ndjson.br')).pipe(zlib.createBrotliDecompress()), crlfDelay: Infinity })[Symbol.asyncIterator]()
  while (lidas < PULAR && !(await linhas.next()).done) lidas++
  let trava = Promise.resolve()
  const proximo = () => trava = trava.then(async () => {   // um leitor por vez
    lote = []
    while (!fim && lote.length < LOTE) { const { value, done } = await linhas.next(); if (done) fim = true; else if (value) lote.push(JSON.parse(value)) }
    return lote
  })
  await Promise.all(Array.from({ length: PARALELO }, async () => {
    for (let l; (l = await proximo()).length;) {
      const q = await importar(l); novas += q; lidas += l.length
      process.stdout.write(`\rNotas: ${fmt(lidas)} de ${fmt(total)} (${fmt(novas)} novas)   `)
    }
  }))
  console.log('\nMarcando notas repetidas…')
  const { data: emit } = await c.from('nfce_d_emitente').select('cnpj')
  for (const e of emit || []) {
    try { await tentar('repetidas', () => c.rpc('nfce_marcar_repetidas', { p_cnpjs: [e.cnpj] })) }
    catch (x) { console.log(`  AVISO: loja ${e.cnpj} sem conferência de repetidas (${x.message})`) }
  }
  const { count, error } = await c.from('nfce_c').select('n', { count: 'exact', head: true })
  if (error) throw new Error(error.message)
  console.log(`\nNotas no banco: ${fmt(count)} (backup: ${fmt(total)}). Espaço usado: ${mb(await tentar('espaço', () => c.rpc('nfce_espaco')))} de 500 MB.`)
  if (lidas !== total || count < total) throw new Error('faltam notas: rode de novo para continuar')
  }

  // XMLs compactados -> Storage (precisa da migração 008); pacotes já enviados são pulados
  if (!process.argv.includes('--sem-xml') && fs.existsSync(path.join(dir, 'indice.json'))) {
    const { arquivos } = JSON.parse(fs.readFileSync(path.join(dir, 'indice.json'), 'utf8')), nomes = Object.keys(arquivos)
    const a = armazem(c, env.VITE_SUPABASE_URL, secret), ja = new Set((await pacotesDe(c, [...new Set(nomes.map(n => n.slice(4, 8)))])).map(p => p.nome))
    let k = 0, bytes = 0
    for (const nome of nomes) {
      const { notas, bytes: tam, sha256, blocos } = arquivos[nome]
      if (!ja.has(nome)) {
        const tudo = fs.readFileSync(path.join(dir, nome + '.pack')), [, pos, n] = blocos.at(-1)
        await tentar('XMLs', () => a.enviarPack(nome, tudo, { notas, bytes: tam, sha256, blocos }, abrirBloco(tudo.subarray(pos, pos + n)).at(-1).chave).then(() => ({}), error => ({ error })))
        const { data: volta, error: ev } = await c.storage.from('xml').download(nome + '.pack')
        if (ev || createHash('sha256').update(Buffer.from(await volta.arrayBuffer())).digest('hex') !== sha256) throw new Error('o pacote ' + nome + ' não voltou igual do Storage')
      }
      bytes += tam; process.stdout.write(`\rXMLs: ${++k} de ${nomes.length} pacotes (${Math.round(bytes / 1e6)} MB)   `)
    }
    console.log()
  }
  console.log('PRONTO')
} catch (e) { console.error('\nERRO: ' + e.message); process.exitCode = 1 }
