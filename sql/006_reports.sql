-- Run in the Supabase SQL editor BEFORE deploying this version. Safe to run again.
begin;
alter table reports add column if not exists reason text;
alter table reports add column if not exists reported_id text;
alter table reports add column if not exists reporter_role text;
alter table reports add column if not exists reporter_name text;
alter table reports add column if not exists reported_name text;
alter table reports add column if not exists status text not null default 'open';
alter table reports add column if not exists resolved_by text;
alter table reports add column if not exists resolved_at timestamptz;
create table if not exists blocked (user_id text primary key, created_at timestamptz default now());

-- Fill in older reports
update reports r set
  reporter_role = case when r.reporter_id = s.user_id then 'user' else 'counselor' end,
  reported_id = case when r.reporter_id = s.user_id then s.counselor_id else s.user_id end
 from sessions s where s.id = r.session_id and r.reported_id is null;

create index if not exists reports_open on reports (created_at) where status = 'open';

-- Chats a person may still report: open now, or ended in the last 48 hours
create or replace function reportable(p_uid text, p_is_counselor boolean) returns jsonb language sql stable as $$
  select coalesce(jsonb_agg(jsonb_build_object('id', s.id, 'ended', s.status = 'ended',
           'name', case when p_is_counselor then u.nickname else c.nickname end) order by s.id desc), '[]'::jsonb)
    from sessions s
    left join users u on u.user_id = s.user_id
    left join counselors c on c.user_id = s.counselor_id
   where (case when p_is_counselor then s.counselor_id else s.user_id end) = p_uid
     and (s.status = 'active' or (s.status = 'ended' and s.ended_at > now() - interval '48 hours')) $$;

create or replace function file_report(p_session bigint, p_reporter text, p_reason text)
returns jsonb language plpgsql as $$
declare s sessions; v reports; v_role text; v_user text; v_counselor text;
begin
  perform pg_advisory_xact_lock(3);
  select * into s from sessions where id = p_session and p_reporter in (user_id, counselor_id)
     and (status = 'active' or (status = 'ended' and ended_at > now() - interval '48 hours'));
  if not found then return jsonb_build_object('result', 'unavailable'); end if;
  if exists (select 1 from reports where session_id = p_session and reporter_id = p_reporter and status = 'open') then
    return jsonb_build_object('result', 'duplicate');
  end if;
  v_role := case when p_reporter = s.user_id then 'user' else 'counselor' end;
  select nickname into v_user from users where user_id = s.user_id;
  select nickname into v_counselor from counselors where user_id = s.counselor_id;
  insert into reports (session_id, reporter_id, reporter_role, reported_id, reason, reporter_name, reported_name)
  values (p_session, p_reporter, v_role,
          case when v_role = 'user' then s.counselor_id else s.user_id end, p_reason,
          case when v_role = 'user' then v_user else v_counselor end,
          case when v_role = 'user' then v_counselor else v_user end)
  returning * into v;
  return jsonb_build_object('result', 'ok', 'report', to_jsonb(v));
end $$;

create or replace function block_user(p_user text) returns jsonb language plpgsql as $$
declare v_active jsonb; v_pending jsonb;
begin
  perform pg_advisory_xact_lock(1);
  insert into blocked (user_id) values (p_user) on conflict do nothing;
  update counselors set active_session_id = null
   where active_session_id in (select id from sessions where user_id = p_user);
  with a as (update sessions set status = 'ended', ended_at = now()
              where user_id = p_user and status = 'active' returning id, counselor_id)
  select coalesce(jsonb_agg(to_jsonb(a)), '[]') into v_active from a;
  with p as (update sessions set status = 'cancelled' where user_id = p_user and status = 'pending'
             returning id, counselor_id, request_msg_id)
  select coalesce(jsonb_agg(to_jsonb(p)), '[]') into v_pending from p;
  delete from waitlist where user_id = p_user;
  return jsonb_build_object('active', v_active, 'pending', v_pending);
end $$;

-- Protect the new table and functions, if 002_security.sql was already run
do $$ begin
  if (select relrowsecurity from pg_class where oid = 'sessions'::regclass) then
    alter table blocked enable row level security;
    if exists (select 1 from pg_roles where rolname = 'service_role') then
      revoke execute on function reportable(text, boolean), file_report(bigint, text, text), block_user(text)
        from public, anon, authenticated;
      grant execute on function reportable(text, boolean), file_report(bigint, text, text), block_user(text)
        to service_role;
    end if;
  end if;
end $$;
commit;
