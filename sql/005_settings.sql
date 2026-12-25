-- Run in the Supabase SQL editor BEFORE using Settings. Safe to run again.
alter table users add column if not exists notify_sound boolean not null default true;
alter table users add column if not exists notify_alerts boolean not null default true;
alter table counselors add column if not exists language text not null default 'English';
alter table counselors add column if not exists notify_sound boolean not null default true;
alter table counselors add column if not exists notify_requests boolean not null default true;
alter table counselors add column if not exists notify_alerts boolean not null default true;
