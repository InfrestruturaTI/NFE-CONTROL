// Pedido do painel para /api/xml: { chaves: [...] } lê; { guardar: [{ chave, gz }] } grava. Usado no PC e na Vercel.
import zlib from 'node:zlib'

export async function atender(corpo, id, { ler, guardar }) {
  if (Array.isArray(corpo?.guardar) && corpo.guardar.length <= 500) {
    const docs = corpo.guardar.map(d => ({ chave: String(d.chave), xml: zlib.gunzipSync(Buffer.from(String(d.gz), 'base64'), { maxOutputLength: 5e6 }).toString('utf8') }))
    return [200, { novas: await guardar(docs, id) }]
  }
  if (Array.isArray(corpo?.chaves) && corpo.chaves.length <= 200 && corpo.chaves.every(c => /^\d{44}$/.test(c))) return [200, { xmls: Object.fromEntries(await ler(corpo.chaves)) }]
  return [400, { erro: 'Pedido inválido' }]
}
