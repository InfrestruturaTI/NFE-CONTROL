-- =====================================================================
--  NF-e Control · migração 008 — XMLs compactados no Storage do Supabase
--  Rodar no SQL Editor depois da 007 (pode rodar de novo sem problema).
--  Os pacotes ficam no bucket privado "xml" (1 GB grátis, separado dos 500 MB do banco).
--  Esta tabela é só o índice. Apenas o servidor (/api/xml, chave secret) acessa os dois.
-- =====================================================================
create table if not exists public.nfce_pacotes (
  nome       text primary key,            -- arquivo no bucket: <nome>.pack
  mes        text not null,               -- AAMM das chaves
  notas      int not null,
  bytes      int not null,
  sha256     text not null,
  blocos     jsonb not null,              -- [[primeira chave, posição, tamanho], ...]
  ultima     text not null,               -- última chave do pacote
  criado_em  timestamptz not null default now()
);
create index if not exists nfce_pacotes_mes on public.nfce_pacotes (mes);
alter table public.nfce_pacotes enable row level security;
revoke all on public.nfce_pacotes from anon, authenticated;
grant select, insert on public.nfce_pacotes to service_role;
drop trigger if exists imutavel on public.nfce_pacotes;
create trigger imutavel before update or delete on public.nfce_pacotes for each row execute function public.nfce_impede_alteracao();

create or replace function public.nfce_espaco_xml() returns bigint language sql stable security definer set search_path = public as $$
  select coalesce(sum(bytes), 0)::bigint from nfce_pacotes $$;
revoke execute on function public.nfce_espaco_xml() from public, anon, authenticated;
grant execute on function public.nfce_espaco_xml() to service_role;

insert into storage.buckets (id, name, public) values ('xml', 'xml', false) on conflict (id) do update set public = false;
notify pgrst, 'reload schema';
