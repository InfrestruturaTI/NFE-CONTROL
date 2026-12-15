-- =====================================================================
--  NF-e Control · migração 009 — resumo pronto (a tela inicial deixa de somar todas as notas)
--  Rodar no SQL Editor depois da 008 (pode rodar de novo sem problema). Não altera nenhuma nota.
--
--  nfce_r guarda as somas por loja, mês e importação. Um gatilho atualiza a cada gravação.
-- =====================================================================
begin;
set local statement_timeout = '10min';
set local lock_timeout = '2min';

create table if not exists public.nfce_r (
  emit smallint not null, m date not null, loja smallint not null, lote int not null,
  q int not null, v bigint not null,          -- quantidade e soma em centavos
  primary key (emit, m, loja, lote)
);
alter table public.nfce_r enable row level security;
drop policy if exists "leitura" on public.nfce_r;
create policy "leitura" on public.nfce_r for select to authenticated using (true);
revoke all on public.nfce_r from anon, authenticated;
grant select on public.nfce_r to authenticated, service_role;

create or replace function public.nfce_somar() returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into nfce_r as r (emit, m, loja, lote, q, v)
    select emit, date_trunc('month', dh)::date, loja, lote, count(*), sum(total) from novas group by 1, 2, 3, 4 order by 1, 2, 3, 4
  on conflict (emit, m, loja, lote) do update set q = r.q + excluded.q, v = r.v + excluded.v;
  return null;
end $$;
revoke execute on function public.nfce_somar() from public, anon, authenticated;

-- segura as gravações enquanto conta o que já existe, para nenhuma nota ficar fora nem contar duas vezes
lock table public.nfce_c in share row exclusive mode;
delete from public.nfce_r where true;
insert into public.nfce_r select emit, date_trunc('month', dh)::date, loja, lote, count(*), sum(total) from public.nfce_c group by 1, 2, 3, 4;
drop trigger if exists somar on public.nfce_c;
create trigger somar after insert on public.nfce_c referencing new table as novas for each statement execute function public.nfce_somar();

create or replace view public.nfce_resumo with (security_invoker = on) as
  with t as (select emit, m, max(loja) as loja, sum(q) as q, sum(v) as v from public.nfce_r group by 1, 2),
  f as (   -- canceladas e repetidas: poucas, buscadas uma a uma pelo índice
    select f.emit, date_trunc('month', c.dh)::date as m, count(*) filter (where f.motivo = 'c') as qc, coalesce(sum(c.total) filter (where f.motivo = 'c'), 0) as vc,
           count(*) filter (where f.motivo = 'r') as qr, coalesce(sum(c.total) filter (where f.motivo = 'r'), 0) as vr
    from public.nfce_fora f
    cross join lateral (select dh, total from public.nfce_c x where x.emit = f.emit and x.n = f.n and x.tp = f.tp and x.cod = f.cod offset 0) c
    group by 1, 2)
  select e.cnpj, to_char(t.m, 'YYYY-MM') as mes, l.loja, l.endereco,
         (t.q - coalesce(f.qc, 0) - coalesce(f.qr, 0))::int as notas, ((t.v - coalesce(f.vc, 0) - coalesce(f.vr, 0)) / 100.0)::float8 as total,
         coalesce(f.qc, 0)::int as canceladas, (coalesce(f.vc, 0) / 100.0)::float8 as total_cancelado,
         coalesce(f.qr, 0)::int as repetidas, (coalesce(f.vr, 0) / 100.0)::float8 as total_repetido
  from t join public.nfce_d_emitente e on e.id = t.emit join public.nfce_d_loja l on l.id = t.loja left join f on f.emit = t.emit and f.m = t.m;

create or replace view public.nfce_importacoes as
  select o.por as importado_por, sum(r.q)::int as notas, max(o.em) as ultima
  from public.nfce_r r join public.nfce_d_lote o on o.id = r.lote group by o.por;

analyze public.nfce_r;
analyze public.nfce_c;
commit;

-- buscas em todas as lojas e todos os meses podem passar dos 8 s padrão no plano gratuito
alter role authenticated set statement_timeout = '30s';
alter role service_role set statement_timeout = '60s';
notify pgrst, 'reload config';
notify pgrst, 'reload schema';

select count(*) as lojas_e_meses, sum(notas) as notas, round(sum(total)::numeric, 2) as faturamento from public.nfce_resumo;