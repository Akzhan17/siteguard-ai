-- Run once in a NEW dedicated project. No existing records are imported.
create role qorgan_app login;
create schema qorgan authorization qorgan_app;
revoke all on schema qorgan from public, anon, authenticated;
alter role qorgan_app set search_path = qorgan;
