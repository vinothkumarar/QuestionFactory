create table public.entrance_calendar_settings (
 id integer primary key check(id=1), paused boolean not null default false
);
insert into public.entrance_calendar_settings(id) values(1);
create table public.entrance_calendar_checks (
 id bigint generated always as identity primary key,
 exam_id uuid not null references public.entrance_exam_calendar(id) on delete restrict,
 checked_at timestamptz not null default now(),
 status text not null check(status in ('updated','verified','review','error','stale','paused')),
 source_url text not null, source_hash text, candidate jsonb not null default '{}',
 evidence jsonb not null default '[]', notice_links jsonb not null default '[]',
 review_state text not null default 'pending' check(review_state in ('pending','dismissed','approved'))
);
create index entrance_calendar_checks_exam_idx on public.entrance_calendar_checks(exam_id,checked_at desc);
alter table public.entrance_calendar_settings enable row level security;
alter table public.entrance_calendar_checks enable row level security;
revoke all on public.entrance_calendar_settings,public.entrance_calendar_checks from anon,authenticated;
grant select,update on public.entrance_calendar_settings to authenticated;
grant select on public.entrance_calendar_checks to authenticated;
grant select,insert,update on public.entrance_calendar_settings,public.entrance_calendar_checks to service_role;
grant usage,select on sequence public.entrance_calendar_checks_id_seq to service_role;
create policy calendar_manage_settings on public.entrance_calendar_settings for all to authenticated using(public.has_admin_permission('exams.manage')) with check(public.has_admin_permission('exams.manage'));
create policy calendar_admin_checks on public.entrance_calendar_checks for select to authenticated using(public.has_admin_permission('exams.manage'));
create function public.calendar_record_check(p_id uuid,p_expected timestamptz,p_status text,p_source text,p_hash text,p_dates jsonb,p_candidate jsonb,p_evidence jsonb,p_links jsonb)
returns text language plpgsql security invoker set search_path='' as $$
declare r public.entrance_exam_calendar%rowtype; d date; f text; o date; c date; s date; e date;
begin
 if (select paused from public.entrance_calendar_settings where id=1 for share) then return 'paused'; end if;
 select * into r from public.entrance_exam_calendar where id=p_id for update;
 if not found or not r.is_published then return 'stale'; end if;
 if r.updated_at is distinct from p_expected then p_status:='stale'; end if;
 if p_status not in ('updated','verified','review','error','stale') then raise exception 'Invalid status'; end if;
 if p_status in ('updated','verified') then
  if p_source is null or p_hash is null or p_source !~ '^https://' or p_hash !~ '^[a-f0-9]{64}$' then raise exception 'Missing evidence'; end if;
  if exists(select 1 from jsonb_object_keys(p_dates) x where x not in ('registration_open','registration_close','exam_start','exam_end')) then raise exception 'Unexpected field'; end if;
  if p_status='updated' then
   for f in select jsonb_object_keys(p_dates) loop
    if to_jsonb(r)->>f is not null then raise exception 'Existing date cannot be replaced automatically'; end if;
    d:=(p_dates->>f)::date;
    if extract(year from d) not between r.exam_year-1 and r.exam_year or (f like 'exam_%' and extract(year from d)<>r.exam_year) then raise exception 'Year mismatch'; end if;
   end loop;
   o:=coalesce((p_dates->>'registration_open')::date,r.registration_open);
   c:=coalesce((p_dates->>'registration_close')::date,r.registration_close);
   s:=coalesce((p_dates->>'exam_start')::date,r.exam_start);
   e:=coalesce((p_dates->>'exam_end')::date,r.exam_end);
   if o>c or s>e then raise exception 'Invalid date order'; end if;
   update public.entrance_exam_calendar set registration_open=o,registration_close=c,exam_start=s,exam_end=e,
   registration_state=case when o is not null and c is not null then case when (now() at time zone 'Asia/Kolkata')::date>c then 'closed' when (now() at time zone 'Asia/Kolkata')::date>=o then 'open' else 'soon' end else r.registration_state end,
   verified_at=now(),source_retrieved_at=now(),source_url=p_source,updated_at=now() where id=p_id;
  else
   update public.entrance_exam_calendar set verified_at=now(),source_retrieved_at=now(),updated_at=now() where id=p_id;
  end if;
 end if;
 update public.entrance_calendar_checks set review_state='dismissed' where exam_id=p_id and review_state='pending' and p_status in ('updated','verified','review');
 insert into public.entrance_calendar_checks(exam_id,status,source_url,source_hash,candidate,evidence,notice_links,review_state)
 values(p_id,p_status,p_source,p_hash,p_candidate,p_evidence,p_links,case when p_status='review' then 'pending' else 'dismissed' end);
 return p_status;
end $$;
revoke all on function public.calendar_record_check(uuid,timestamptz,text,text,text,jsonb,jsonb,jsonb,jsonb) from public,anon,authenticated;
grant execute on function public.calendar_record_check(uuid,timestamptz,text,text,text,jsonb,jsonb,jsonb,jsonb) to service_role;
-- Admin manual verification: explicit dates, official source, and audit record.
create function public.calendar_admin_save(p_id uuid,p_code text,p_year integer,p_name text,p_category text,p_official text,p_source text,p_dates jsonb,p_check_id bigint default null)
returns uuid language plpgsql security definer set search_path='' as $$
declare rid uuid; o date; c date; s date; e date; st text;
begin
 if auth.uid() is null or not public.has_admin_permission('exams.manage') then raise exception 'Forbidden' using errcode='42501'; end if;
 if p_official !~ '^https://[^/@ ]+' or p_source !~ '^https://[^/@ ]+' or p_year not between 2025 and 2100 then raise exception 'Invalid source/year'; end if;
 o:=(p_dates->>'registration_open')::date;c:=(p_dates->>'registration_close')::date;s:=(p_dates->>'exam_start')::date;e:=(p_dates->>'exam_end')::date;
 if o>c or s>e or (s is not null and extract(year from s)<>p_year) or (e is not null and extract(year from e)<>p_year)
 or (o is not null and extract(year from o) not between p_year-1 and p_year) or (c is not null and extract(year from c) not between p_year-1 and p_year) then raise exception 'Invalid dates'; end if;
 st:=case when c is not null and (now() at time zone 'Asia/Kolkata')::date>c then 'closed' when o is not null and c is not null and (now() at time zone 'Asia/Kolkata')::date>=o then 'open' when o is not null and (now() at time zone 'Asia/Kolkata')::date<o then 'soon' else 'announced' end;
 if p_id is null then
  insert into public.entrance_exam_calendar(exam_code,exam_year,exam_name,category,official_url,source_url,registration_open,registration_close,exam_start,exam_end,registration_state,verified_at,source_retrieved_at,is_published)
  values(p_code,p_year,p_name,p_category,p_official,p_source,o,c,s,e,st,now(),now(),true) returning id into rid;
 else
  update public.entrance_exam_calendar set registration_open=o,registration_close=c,exam_start=s,exam_end=e,registration_state=st,source_url=p_source,verified_at=now(),source_retrieved_at=now(),updated_at=now() where id=p_id returning id into rid;
 end if;
 if rid is null then raise exception 'Exam not found'; end if;
 if p_check_id is not null then update public.entrance_calendar_checks set review_state='approved' where id=p_check_id and exam_id=rid and status='review' and review_state='pending'; if not found then raise exception 'Review no longer pending'; end if; end if;
 insert into public.entrance_calendar_checks(exam_id,status,source_url,candidate,evidence,review_state) values(rid,'updated',p_source,p_dates,jsonb_build_array('Manually verified by authorized exam admin'),'approved');
 return rid;
end $$;
revoke all on function public.calendar_admin_save(uuid,text,integer,text,text,text,text,jsonb,bigint) from public,anon;
grant execute on function public.calendar_admin_save(uuid,text,integer,text,text,text,text,jsonb,bigint) to authenticated;
