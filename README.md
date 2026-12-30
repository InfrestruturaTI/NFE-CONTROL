# NF-e Control

Painel de NFC-e do Grupo Cajupar: notas por unidade, busca, comparativo entre lojas, contas sem nota e download de XML.

React + Vite no navegador, Supabase (banco, login e arquivos) e funções da Vercel.

## Pastas

| Pasta | O que tem |
|---|---|
| `painel-app/` | Código do painel (React + TypeScript) |
| `api/` | Funções da Vercel: `admin.js` (usuários), `xml.js` (XMLs, exige login), `robo.js` (aba Buscar XMLs, administradores e gestores) e `robo-agente.js` (chamada pelo robô, exige `ROBO_CHAVE`) |
| `supabase/` | Estrutura do banco. `INSTALAR-TUDO.sql` reúne as migrações 001 a 010; a `011_automacao.sql` (aba Buscar XMLs) roda depois |
| `scripts/` | Carga do banco e arquivo compacto de XMLs (Node.js) |
| `robo/` | Robô em Python que roda num PC da empresa, exporta os XMLs nos servidores das lojas e importa no site. Comandado pela aba **Buscar XMLs** ([como instalar](robo/README.md)) |
| `consultas/` | Consultas para rodar no SSMS do servidor da loja (somente leitura) |
| `ferramentas/` | Scripts do Windows para exportar e processar XMLs |

## Rodar no PC

1. Instale o [Node.js](https://nodejs.org).
2. Copie `painel-app/.env.example` para `painel-app/.env.local` e preencha com a URL e a chave **publishable** do Supabase.
3. Para gerenciar usuários no PC, acrescente `SUPABASE_SECRET_KEY` no mesmo arquivo (opcional).
4. Abra `Abrir Sistema Local.bat`.

## Banco novo

Rode `supabase/INSTALAR-TUDO.sql` no SQL Editor do projeto. Depois, para carregar o backup compacto:

```
npm install
node scripts/carregar-banco.mjs "../backup-compactado"
```

A carga pode ser interrompida e retomada, sem duplicar notas. Ela para sozinha antes do limite do plano gratuito.

## Publicar na Vercel

Importe este repositório e deixe **Root Directory vazio** (não escolha `painel-app`, senão o build falha e as funções de `api/` não sobem). O `vercel.json` já define o build. Variáveis de ambiente:

| Variável | Valor |
|---|---|
| `VITE_SUPABASE_URL` | URL do projeto |
| `VITE_SUPABASE_PUBLISHABLE_KEY` | Chave publishable |
| `SUPABASE_SECRET_KEY` | Chave secret (só no servidor, nunca com prefixo `VITE_`) |
| `ADMIN_EMAILS` | Opcional: e-mails dos administradores fixos, separados por vírgula |
| `ROBO_CHAVE` | Chave do robô da aba Buscar XMLs. Texto aleatório de 32 letras ou mais, igual ao do PC do robô |

## Papéis

- **Administrador:** acesso total.
- **Gestor:** gerencia apenas usuários comuns e controla a busca de XMLs.
- **Usuário:** consulta o painel.

## O que não entra no repositório

Notas, XMLs, CSVs, backups, resultados de consultas e chaves. O `.gitignore` já bloqueia esses arquivos.