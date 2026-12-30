// Banco central (Supabase). Os valores vêm de variáveis de ambiente, fora do código:
//   local:  painel-app/.env.local (modelo em .env.example, não vai para o Git)
//   Vercel: Settings > Environment Variables
// Só a chave PUBLISHABLE pode ir para o navegador (é pública por natureza; quem protege os dados são as
// regras de supabase/*.sql). A secret fica apenas na função /api/admin, no servidor.
// Sem as variáveis, o painel funciona no modo local (dados publicados + importações no navegador).
export const SUPABASE_URL: string = import.meta.env.VITE_SUPABASE_URL || ''
export const SUPABASE_ANON_KEY: string = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || ''

// XMLs ficam compactados fora do banco: no site, no Storage do Supabase (api/xml.js); no painel local
// (npm run dev), na pasta backup-compactado do PC. Aberto como arquivo (file://), não há servidor.
export const API_XML = location.protocol === 'file:' ? '' : '/api/xml'

// Função de admin (Vercel). Com o painel aberto como arquivo local, usa a do site publicado.
// Só nesse caso é preciso informar VITE_SITE_URL (https://.../) em .env.local.
export const SITE: string = import.meta.env.VITE_SITE_URL || 'http://localhost:5173/'
export const API_ADMIN = (location.protocol === 'file:' ? SITE.slice(0, -1) : '') + '/api/admin'
export const API_ROBO = API_ADMIN.replace(/admin$/, 'robo')   // controle do robô (aba Buscar XMLs)
