-- Run in the Supabase SQL editor after 003. Safe to run again.
-- One nickname per person across users AND counselors, ignoring capitals and extra spaces.
begin;
create or replace function nick_key(p text) returns text language sql immutable as $$
  select lower(regexp_replace(btrim(p), '\s+', ' ', 'g')) $$;

create index if not exists users_nick_key on users (nick_key(nickname));
create index if not exists counselors_nick_key on counselors (nick_key(nickname));

create or replace function guard_nickname() returns trigger language plpgsql as $$
begin
  if new.nickname is null then return new; end if;
  perform pg_advisory_xact_lock(2);  -- two people picking the same name at once: one waits, then fails
  if exists (select 1 from users where nick_key(nickname) = nick_key(new.nickname) and user_id <> new.user_id)
     or exists (select 1 from counselors where nick_key(nickname) = nick_key(new.nickname) and user_id <> new.user_id) then
    raise exception 'nickname_taken';
  end if;
  return new;
end $$;

-- Existing duplicates: counselors keep theirs first, then one user. The others are asked to choose again.
with everyone as (
  select 'c' as src, user_id, nickname from counselors where nickname is not null
  union all select 'u', user_id, nickname from users where nickname is not null),
ranked as (
  select src, user_id, nickname,
         first_value(user_id) over (partition by nick_key(nickname) order by src, user_id) as owner
    from everyone),
u as (update users set nickname = null, state = null from ranked r
       where r.src = 'u' and users.user_id = r.user_id and r.user_id <> r.owner)
update counselors set nickname = null, state = null from ranked r
 where r.src = 'c' and counselors.user_id = r.user_id and r.user_id <> r.owner;

drop trigger if exists users_nickname_guard on users;
create trigger users_nickname_guard before insert or update of nickname on users
  for each row execute function guard_nickname();
drop trigger if exists counselors_nickname_guard on counselors;
create trigger counselors_nickname_guard before insert or update of nickname on counselors
  for each row execute function guard_nickname();
commit;
