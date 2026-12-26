# Bonga anonymous counseling bot

## Deploy (in this order)
1. Test on a separate bot token and Supabase project first.
2. Pick a quiet time and stop the running bot. Turn off auto-deploy on your host.
3. Back up the database, then run `sql/001_schema.sql`, `sql/003_updates.sql`, `sql/004_unique_nicknames.sql` and `sql/005_settings.sql`, `sql/006_reports.sql`, `sql/007_delete_keeps_reportable.sql` in the Supabase SQL editor.
4. Set `SUPABASE_KEY` to the service_role (secret) key. Keep it only in your host's environment.
5. Deploy this code. Start command is unchanged: `python counseling_bot.py`.
6. Run `sql/002_security.sql`.

Environment: `BOT_TOKEN`, `SUPABASE_URL`, `SUPABASE_KEY`, `ADMIN_IDS`, optional `SUPER_ADMIN_ID`.
Run only one copy of the bot. After editing rows by hand in Supabase, restart it (data is cached for an hour).

## After deploying
- Existing users and counselors are asked for a nickname and topics on their next message.
  That first message is not relayed.
- Counselors who existed only in the old hardcoded list (with no database row) must be invited again.

## Threads for counselors (optional)
Turn on Threaded Mode for the bot in @BotFather, then restart. It applies to the whole bot,
so check both the user and counselor screens on real phones. Without it, counselors switch in
My Counselees. Choose a mode before launch: switching with chats open strands those chats' threads.

## Chatting
Reply, edit, albums, files, voice, stickers and GIFs work as in any Telegram chat. A counselor replies to a
user's message to answer that user. Telegram does not tell bots about deletions, so reply `/del` to your own
message to delete it for both sides (within 48 hours). Files stay on Telegram; only their file IDs are stored.

## Clean chat
Used menus, notices and button presses are deleted. Chat messages, unanswered request cards, urgent-help text,
admin alerts, broadcasts and the one message carrying the menu buttons stay. Chat started, ended and nickname-change notices also stay. Set `CLEAN_CHAT=off` to stop
removing menus and button presses.

## Deleting data
Users can erase their account and history in Settings. Report records and the block list are kept, and a bare record
(Telegram IDs and times) of chats from the last 48 hours stays that long so they can still be reported.

## Reports
Reports go to the admins, never to the person they are about. Add a second admin to `ADMIN_IDS`.

## Updating an existing install
Run `sql/003_updates.sql` then `sql/004_unique_nicknames.sql` and `sql/005_settings.sql`, `sql/006_reports.sql`, `sql/007_delete_keeps_reportable.sql` before deploying. Run only one copy of the bot: its cache depends on it.

## To do
- A native speaker should review the Amharic text in `bonga/texts.py`.
- Add local emergency numbers to the `urgent` message.

## Tests
`TEST_DSN="..." python -m tests.test_flow` (needs `psycopg` and a throwaway UTF-8 Postgres; it wipes it).
