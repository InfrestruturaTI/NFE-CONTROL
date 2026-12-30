-- =====================================================================
--  NF-e Control · migração 011 — controle do robô que exporta os XMLs (aba Buscar XMLs)
--  Rodar no SQL Editor depois da 010 (pode rodar de novo sem problema). Não toca em nenhuma nota.
--  O navegador não lê nem grava estas tabelas: tudo passa por /api/robo (chave secret).
-- =====================================================================
begin;

create table if not exists public.robo_estado (
  id             int primary key default 1 check (id = 1),
  visto_em       timestamptz,                      -- último sinal do robô
  pc             text not null default '',
  master_control boolean not null default false,   -- o programa de acesso remoto está aberto?
  bloqueado      boolean not null default false,   -- tela do Windows bloqueada: o robô não consegue clicar
  servidores     jsonb not null default '[]'       -- nomes que o robô conhece
);
insert into public.robo_estado (id) values (1) on conflict do nothing;

create table if not exists public.robo_execucoes (
  id           bigint generated always as identity primary key,
  inicio       date not null,                      -- período das notas, os dois dias inclusive
  fim          date not null,
  status       text not null default 'na_fila' check (status in ('na_fila', 'rodando', 'concluida', 'com_falhas', 'cancelada', 'interrompida')),
  parar        boolean not null default false,
  detalhe      text not null default '',
  criado_em    timestamptz not null default now(),
  criado_por   uuid,
  criado_email text not null default '',
  iniciado_em  timestamptz,
  terminado_em timestamptz,
  check (inicio <= fim)
);

-- banco que recebeu a primeira versão desta migração (busca por mês): passa para datas
do $$ begin
  if exists (select 1 from information_schema.columns where table_schema = 'public' and table_name = 'robo_execucoes' and column_name = 'mes') then
    alter table public.robo_execucoes add column if not exists inicio date, add column if not exists fim date;
    alter table public.robo_execucoes alter column mes drop not null, alter column modo drop not null;
    update public.robo_execucoes set inicio = (mes || '-01')::date, fim = ((mes || '-01')::date + interval '1 month - 1 day')::date where inicio is null;
    alter table public.robo_execucoes alter column inicio set not null, alter column fim set not null;
  end if;
end $$;

-- mouse e teclado são um só: nunca duas execuções abertas ao mesmo tempo
create unique index if not exists robo_uma_por_vez on public.robo_execucoes ((true)) where status in ('na_fila', 'rodando');

create table if not exists public.robo_itens (
  execucao     bigint not null references public.robo_execucoes (id) on delete cascade,
  servidor     text not null,
  ordem        int not null,
  status       text not null default 'aguardando' check (status in ('aguardando', 'rodando', 'importando', 'ok', 'atencao', 'falha', 'cancelado')),
  etapa        int not null default 0,
  etapa_nome   text not null default '',
  notas        int,                                -- quantas o Colibri disse que exportou
  importadas   int,                                -- lidas do .zip e enviadas ao banco
  canceladas   int,
  detalhe      text not null default '',
  iniciado_em  timestamptz,
  terminado_em timestamptz,
  primary key (execucao, servidor)
);

create table if not exists public.robo_log (
  id       bigint generated always as identity primary key,
  execucao bigint not null references public.robo_execucoes (id) on delete cascade,
  em       timestamptz not null default now(),
  nivel    text not null default 'INFO',
  texto    text not null
);
create index if not exists robo_log_execucao on public.robo_log (execucao, id);

do $$ declare t text; begin
  foreach t in array array['robo_estado', 'robo_execucoes', 'robo_itens', 'robo_log'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
    execute format('grant select, insert, update, delete on public.%I to service_role', t);
  end loop;
end $$;

commit;
notify pgrst, 'reload schema';
select 'Migração 011 aplicada' as resultado;
