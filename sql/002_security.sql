-- Run ONLY after SUPABASE_KEY in your host is the service_role (secret) key.
-- With the anon key, the bot stops working once this runs.
do $$
declare t text;
begin
  foreach t in array array['users','counselors','counselor_invites','messages','topics',
                           'user_topics','counselor_topics','sessions','waitlist','reports']
                           || case when to_regclass('message_links') is null then '{}'::text[] else array['message_links'] end
                           || case when to_regclass('blocked') is null then '{}'::text[] else array['blocked'] end loop
    execute format('alter table %I enable row level security', t);
  end loop;
end $$;
revoke execute on all functions in schema public from public, anon, authenticated;
grant execute on all functions in schema public to service_role;
