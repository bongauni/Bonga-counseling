# Bonga anonymous counseling bot

## Deploy (in this order)
1. Test on a separate bot token and Supabase project first.
2. Pick a quiet time and stop the running bot. Turn off auto-deploy on your host.
3. Back up the database, then run `sql/001_schema.sql` in the Supabase SQL editor.
4. Set `SUPABASE_KEY` to the service_role (secret) key. Keep it only in your host's environment.
5. Deploy this code. Start command is unchanged: `python counseling_bot.py`.
6. Run `sql/002_security.sql`.

Environment: `BOT_TOKEN`, `SUPABASE_URL`, `SUPABASE_KEY`, `ADMIN_IDS`, optional `SUPER_ADMIN_ID`.
Run only one copy of the bot.

## After deploying
- Existing users and counselors are asked for a nickname and topics on their next message.
  That first message is not relayed.
- Counselors who existed only in the old hardcoded list (with no database row) must be invited again.

## Threads for counselors (optional)
Turn on Threaded Mode for the bot in @BotFather, then restart. It applies to the whole bot,
so check both the user and counselor screens on real phones. Without it, counselors switch in
My Counselees. Choose a mode before launch: switching with chats open strands those chats' threads.

## To do
- A native speaker should review the Amharic text in `bonga/texts.py`.
- Add local emergency numbers to the `urgent` message.

## Tests
`TEST_DSN="..." python -m tests.test_flow` (needs `psycopg` and a throwaway UTF-8 Postgres; it wipes it).
