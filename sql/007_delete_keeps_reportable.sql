-- Run in the Supabase SQL editor after 006. Safe to run again.
-- After a user deletes their data, chats from the last 48 hours stay as a bare record so they can be reported.
begin;
alter table sessions add column if not exists wiped_at timestamptz;

create or replace function reset_user(p_user text) returns jsonb language plpgsql as $$
declare v jsonb;
begin
  perform pg_advisory_xact_lock(1);
  if not exists (select 1 from users where user_id = p_user) then
    return jsonb_build_object('result', 'missing');
  end if;
  select coalesce(jsonb_agg(jsonb_build_object('counselor_id', counselor_id)), '[]') into v
    from sessions where user_id = p_user and status in ('active','pending');
  update counselors set active_session_id = null
   where active_session_id in (select id from sessions where user_id = p_user);
  delete from message_links where user_id = p_user;
  delete from messages where user_id = p_user;
  update sessions set status = 'ended', ended_at = now() where user_id = p_user and status = 'active';
  delete from sessions where user_id = p_user
     and (status <> 'ended' or ended_at is null or ended_at <= now() - interval '48 hours');
  update sessions set wiped_at = coalesce(wiped_at, now()), request_msg_id = null where user_id = p_user;
  delete from user_topics where user_id = p_user;
  delete from waitlist where user_id = p_user;
  delete from users where user_id = p_user;
  return jsonb_build_object('result', 'ok', 'counselors', v);
end $$;

-- A wiped chat carries no name, and its former user no longer sees it
create or replace function reportable(p_uid text, p_is_counselor boolean) returns jsonb language sql stable as $$
  select coalesce(jsonb_agg(jsonb_build_object('id', s.id, 'ended', s.status = 'ended',
           'name', case when not p_is_counselor then c.nickname when s.wiped_at is null then u.nickname end)
           order by s.id desc), '[]'::jsonb)
    from sessions s
    left join users u on u.user_id = s.user_id
    left join counselors c on c.user_id = s.counselor_id
   where (case when p_is_counselor then s.counselor_id else s.user_id end) = p_uid
     and (p_is_counselor or s.wiped_at is null)
     and (s.status = 'active' or (s.status = 'ended' and s.ended_at > now() - interval '48 hours')) $$;

create or replace function file_report(p_session bigint, p_reporter text, p_reason text)
returns jsonb language plpgsql as $$
declare s sessions; v reports; v_role text; v_user text; v_counselor text;
begin
  perform pg_advisory_xact_lock(3);
  select * into s from sessions where id = p_session and p_reporter in (user_id, counselor_id)
     and (wiped_at is null or p_reporter = counselor_id)
     and (status = 'active' or (status = 'ended' and ended_at > now() - interval '48 hours'));
  if not found then return jsonb_build_object('result', 'unavailable'); end if;
  if exists (select 1 from reports where session_id = p_session and reporter_id = p_reporter and status = 'open') then
    return jsonb_build_object('result', 'duplicate');
  end if;
  v_role := case when p_reporter = s.user_id then 'user' else 'counselor' end;
  if s.wiped_at is null then select nickname into v_user from users where user_id = s.user_id; end if;
  select nickname into v_counselor from counselors where user_id = s.counselor_id;
  insert into reports (session_id, reporter_id, reporter_role, reported_id, reason, reporter_name, reported_name)
  values (p_session, p_reporter, v_role,
          case when v_role = 'user' then s.counselor_id else s.user_id end, p_reason,
          case when v_role = 'user' then v_user else v_counselor end,
          case when v_role = 'user' then v_counselor else v_user end)
  returning * into v;
  return jsonb_build_object('result', 'ok', 'report', to_jsonb(v));
end $$;

create or replace function purge_wiped() returns int language plpgsql as $$
declare n int;
begin
  delete from sessions where wiped_at is not null and ended_at <= now() - interval '48 hours';
  get diagnostics n = row_count;
  return n;
end $$;

do $$ begin
  if (select relrowsecurity from pg_class where oid = 'sessions'::regclass)
     and exists (select 1 from pg_roles where rolname = 'service_role') then
    revoke execute on function purge_wiped() from public, anon, authenticated;
    grant execute on function purge_wiped() to service_role;
  end if;
end $$;
commit;
