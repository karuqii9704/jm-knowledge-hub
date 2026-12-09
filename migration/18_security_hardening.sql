-- Security hardening. Idempotent: safe to run more than once.
-- Run after migrations 1-17. Applied automatically on merge to main by
-- .github/workflows/migrate.yml.
--
-- 1. save_quiz_question (8 arguments) no longer depends on the 7-argument
--    version that migration 13 dropped; the editor can save questions again.
-- 2. touch_presence only updates a presence row that belongs to the caller.
-- 3. Remove leftover table privileges that the app never uses
--    (TRUNCATE/REFERENCES/TRIGGER, anon access to devices and the old
--    analytics views). Reads/writes through RLS are unchanged.

-- 1. Quiz editor RPC ----------------------------------------------------------
create or replace function public.save_quiz_question(
  p_id text,
  p_session_id text,
  p_question text,
  p_correct_answer text,
  p_explanation text,
  p_source_ref text,
  p_active boolean,
  p_distractors text[]
)
returns text
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_id text;
  v_list text[];
  v_session text := btrim(coalesce(p_session_id, ''));
  v_old_session text;
  v_old_active boolean;
  v_active_count integer;
  v_answer_count integer;
begin
  perform public.assert_hub_editor();

  select array_agg(btrim(u.value) order by u.position) into v_list
  from unnest(p_distractors) with ordinality as u(value, position)
  where btrim(coalesce(u.value, '')) <> '';

  if v_list is not null and (
    cardinality(v_list) not between 3 and 6
    or exists (
      select 1 from unnest(v_list) as d(value)
      where char_length(d.value) > 500
         or lower(d.value) = lower(btrim(coalesce(p_correct_answer, '')))
    )
    or (select count(distinct lower(d.value)) from unnest(v_list) as d(value)) <> cardinality(v_list)
  ) then
    raise exception 'Isi 3–6 pengecoh yang berbeda satu sama lain dan dari jawaban benar, atau kosongkan semua.';
  end if;

  -- Serialize edits so concurrent writes cannot bypass the per-session minimums.
  perform pg_advisory_xact_lock(73510428);
  if not exists (select 1 from public.quiz_sessions s where s.id = v_session) then
    raise exception 'Pilih sesi quiz yang valid.';
  end if;
  if p_question is null or char_length(btrim(p_question)) not between 10 and 600
     or p_correct_answer is null or char_length(btrim(p_correct_answer)) not between 1 and 500
     or p_explanation is null or char_length(btrim(p_explanation)) not between 1 and 2000
     or p_source_ref is null or char_length(btrim(p_source_ref)) not between 1 and 300 then
    raise exception 'Pertanyaan, jawaban, penjelasan, atau referensi tidak valid.';
  end if;

  if p_id is null or btrim(p_id) = '' then
    v_id := v_session || '-q-' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 12);
    insert into public.quiz_questions (
      id, session_id, question, correct_answer, explanation, source_ref, active, distractors
    ) values (
      v_id, v_session, btrim(p_question), btrim(p_correct_answer),
      btrim(p_explanation), btrim(p_source_ref), coalesce(p_active, true), v_list
    );
    return v_id;
  end if;

  select q.session_id, q.active into v_old_session, v_old_active
  from public.quiz_questions q
  where q.id = p_id
  for update;
  if not found then
    raise exception 'Soal tidak ditemukan.';
  end if;

  update public.quiz_questions
  set session_id = v_session,
      question = btrim(p_question),
      correct_answer = btrim(p_correct_answer),
      explanation = btrim(p_explanation),
      source_ref = btrim(p_source_ref),
      active = coalesce(p_active, true)
  where id = p_id;
  -- Separate statement, like the previous wrapper: the stale-distractor trigger
  -- (migration 10) fires on the answer change above, then the curated list wins.
  update public.quiz_questions set distractors = v_list where id = p_id;
  v_id := p_id;

  if v_old_active then
    select count(*), count(distinct q.correct_answer)
      into v_active_count, v_answer_count
    from public.quiz_questions q
    where q.session_id = v_old_session and q.active;
    if v_active_count < 10 or v_answer_count < 4 then
      raise exception 'Setiap sesi harus menyisakan 10 soal aktif dan 4 jawaban benar yang berbeda.';
    end if;
  end if;
  return v_id;
end;
$$;

revoke all on function public.save_quiz_question(text, text, text, text, text, text, boolean, text[]) from public, anon;
grant execute on function public.save_quiz_question(text, text, text, text, text, text, boolean, text[]) to authenticated;

-- 2. Presence: a caller can only refresh its own row --------------------------
create or replace function public.touch_presence(
  p_visitor_id text, p_session_id text, p_ip text, p_ua text, p_path text,
  p_lang text, p_tz text, p_screen text
)
returns void
language plpgsql
security definer
set search_path = public
as $$
begin
  perform public.assert_hub_member();
  insert into public.hub_presence(
    visitor_id, session_id, ip, ua, path, lang, tz, screen, user_id, last_seen
  )
  values (
    p_visitor_id, p_session_id, p_ip, p_ua, p_path, p_lang, p_tz, p_screen, auth.uid(), now()
  )
  on conflict (visitor_id) do update
    set session_id = excluded.session_id,
        ip = excluded.ip,
        ua = excluded.ua,
        path = excluded.path,
        lang = excluded.lang,
        tz = excluded.tz,
        screen = excluded.screen,
        user_id = excluded.user_id,
        last_seen = now()
    where public.hub_presence.user_id is null
       or public.hub_presence.user_id = auth.uid();
end;
$$;

revoke all on function public.touch_presence(text, text, text, text, text, text, text, text) from public, anon;
grant execute on function public.touch_presence(text, text, text, text, text, text, text, text) to authenticated;

-- 3. Leftover privileges -------------------------------------------------------
-- PostgREST never issues TRUNCATE/REFERENCES/TRIGGER; TRUNCATE also bypasses RLS.
revoke truncate, references, trigger on all tables in schema public from anon, authenticated;
alter default privileges in schema public revoke truncate, references, trigger on tables from anon, authenticated;

-- Devices are per-account; anon has no use for the table.
revoke all on public.devices from anon;

-- Raw analytics views are read only through admin RPCs (get_hub_stats/get_hub_recent).
revoke all on public.hub_stats, public.hub_recent from anon, authenticated;
