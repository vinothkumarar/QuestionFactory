-- DRAFT: additive only, after phase8. No ordinary questions, tests, or
-- progression changes. Existing delivery gate remains disabled by default.
begin;
create function eib_private.current_catalog_path(p_candidate uuid)
returns boolean language sql stable security invoker set search_path='' as $$
 select coalesce((select count(*)=1
   from eib_private.candidates c
   join public.subtopics s on s.code=c.subtopic_code and s.is_master_active is true
   join public.question_cire_catalog cat on cat.subtopic_code=c.subtopic_code and cat.subtopic_id=s.id
     and cat.source_sha=c.catalog_revision and cat.catalog->'_cire_review'->>'status'='active'
   cross join lateral jsonb_array_elements(coalesce(cat.catalog->'concepts','[]'::jsonb)) co
   cross join lateral jsonb_array_elements(coalesce(co->'patterns','[]'::jsonb)) qp
   cross join lateral jsonb_array_elements(coalesce(qp->'possibilities','[]'::jsonb)) p
   where c.id=p_candidate and p->>'id'=c.possibility_id
     and lower(coalesce(p->>'status','')) not in ('rejected','disabled','archived','deprecated','inactive','retired','deleted')),false)
$$;
revoke all on function eib_private.current_catalog_path(uuid) from public,anon,authenticated;
grant execute on function eib_private.current_catalog_path(uuid) to service_role;

create function eib_private.require_current_premium()
returns timestamptz language plpgsql security invoker set search_path='' as $$
declare u uuid:=auth.uid(); m jsonb; d jsonb; expiry timestamptz;
begin
 if u is null or not exists(select 1 from public.profiles where id=u and lower(role)='student' and is_active is true)
 then raise exception 'not authorized' using errcode='42501';end if;
 perform 1 from eib_private.delivery_control where singleton and premium_delivery_enabled for share;
 if not found then raise exception 'delivery disabled' using errcode='42501';end if;
 m:=public.examhub_subscription_status();d:=public.examhub_student_session_status();expiry:=(m->>'expires_at')::timestamptz;
 if m->>'plan' is distinct from 'premium' or m->'can_pyq' is distinct from 'true'::jsonb
  or m->'legacy_pending_review' is distinct from 'false'::jsonb or expiry is null or expiry<=clock_timestamp()
  or d->'allowed' is distinct from 'true'::jsonb or d->'paid' is distinct from 'true'::jsonb or d->>'code' is distinct from 'OK'
  then raise exception 'current Premium session required' using errcode='42501';end if;
 return expiry;
end $$;
revoke all on function eib_private.require_current_premium() from public,anon,authenticated,service_role;

-- Automatic session creation from reviewed, currently mapped, premium-channel
-- candidates. Serialize starts for each authenticated student. Correctly
-- answered candidates never repeat; untouched candidates precede retries.
-- A single active EIB session is resumed instead of allocating duplicates.
create function public.eib_start_premium(p_subtopic_code text default null,p_question_count integer default 20)
returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); expiry timestamptz; started timestamptz; deadline timestamptz; sid uuid; mid uuid; ids uuid[]; cid uuid; n int;
begin
 if p_question_count is null or p_question_count not between 1 and 20 or
   (p_subtopic_code is not null and p_subtopic_code !~ '^[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+$')
 then raise exception 'invalid practice request' using errcode='22023'; end if;
 expiry:=eib_private.require_current_premium();
 perform pg_advisory_xact_lock(hashtextextended('eib:start:'||u::text,0));
 expiry:=eib_private.require_current_premium();
 select t.id into sid from public.test_sessions t
  join eib_private.delivery_manifests m on m.channel='premium' and m.scope_id=t.id
  where t.user_id=u and t.session_type='eib_pyq' and t.submitted_at is null
    and t.started_at<=clock_timestamp() and t.expires_at>clock_timestamp()
  order by t.started_at desc,t.id limit 1 for update of t;
 if found then
   -- Resume the existing attempt even if the caller requested another filter.
   -- Do not silently replace a paper whose source/release has been revoked.
   return public.eib_premium_paper(sid)||jsonb_build_object('resumed',true);
 end if;
 with owned as (
   select m.id from eib_private.delivery_manifests m join public.test_sessions t on t.id=m.scope_id
     and t.user_id=u and t.session_type='eib_pyq' where m.channel='premium'
 ), served as (
   select i.candidate_id,count(*) served_count,
     bool_or(a.selected_option=substr('ABCD',q.correct_index+1,1)) correctly_answered
   from owned o join eib_private.delivery_items i on i.manifest_id=o.id
   join eib_private.candidates q on q.id=i.candidate_id
   left join eib_private.practice_responses a on a.manifest_id=i.manifest_id and a.candidate_id=i.candidate_id
   group by i.candidate_id
 ), available as (
   select c.id,coalesce(s.served_count,0) served_count
   from eib_private.candidates c join eib_private.source_approvals f on f.reference_id=c.reference_id
   join eib_private.reviews v on v.candidate_id=c.id
   join eib_private.releases r on r.candidate_id=c.id
   left join served s on s.candidate_id=c.id
   where (p_subtopic_code is null or c.subtopic_code=p_subtopic_code)
     and f.revoked_at is null and r.revoked_at is null and r.channel='premium'
     and v.verdict='pass' and v.reviewer<>c.created_by and v.reviewer<>r.approved_by
     and not coalesce(s.correctly_answered,false) and eib_private.current_catalog_path(c.id)
   order by coalesce(s.served_count,0),c.id limit p_question_count
 )
 select array_agg(id order by served_count,id) into ids from available;
 n:=coalesce(cardinality(ids),0);
 if n=0 then return jsonb_build_object('available',false,'reason','no_eligible_questions','questions','[]'::jsonb);end if;
 for cid in select x from unnest(ids) u0(x) order by x loop
   if not eib_private.lock_delivery_candidate(cid,'premium') or not eib_private.current_catalog_path(cid)
   then raise exception 'paper changed; retry selection' using errcode='42501';end if;
 end loop;
 expiry:=eib_private.require_current_premium();
 started:=clock_timestamp();deadline:=least(started+interval '24 hours',expiry);
 if deadline<=started then raise exception 'session unavailable' using errcode='42501';end if;
 sid:=gen_random_uuid();
 insert into public.test_sessions(id,user_id,started_at,expires_at,session_type,total_questions,duration_seconds,exam_name)
 values(sid,u,started,deadline,'eib_pyq',n,greatest(1,extract(epoch from (deadline-started))::int),'Premium PYQ-inspired practice');
 insert into eib_private.delivery_manifests(channel,scope_id,prepared_by) values('premium',sid,u) returning id into mid;
 insert into eib_private.delivery_items(manifest_id,position,candidate_id)
  select mid,ord::int,x from unnest(ids) with ordinality u0(x,ord);
 insert into eib_private.audit(actor,action,target) values(u,'auto_prepare_premium',mid::text);
 return public.eib_premium_paper(sid)||jsonb_build_object('resumed',false);
end $$;
revoke all on function public.eib_start_premium(text,integer) from public,anon,authenticated;
grant execute on function public.eib_start_premium(text,integer) to authenticated;

-- History is owner-only, summary-only, and never exposes question/answer data.
-- Unlike ordinary results, this EIB view retains Phase 8's stricter active
-- Premium requirement. Revoked results are listed as blocked, not disclosed.
create function public.eib_premium_history(p_limit int default 20,p_offset int default 0)
returns jsonb language plpgsql security definer set search_path='' as $$
declare u uuid:=auth.uid(); result jsonb;
begin
 if p_limit is null or p_limit not between 1 and 100 or p_offset is null or p_offset not between 0 and 10000
 then raise exception 'invalid page' using errcode='22023';end if;
 perform eib_private.require_current_premium();
 select coalesce(jsonb_agg(x.row_data order by x.started_at desc,x.session_id),'[]'::jsonb) into result
 from (
  select t.started_at,t.id session_id,jsonb_build_object('session_id',t.id,'started_at',t.started_at,'expires_at',t.expires_at,
   'submitted_at',t.submitted_at,'total_questions',t.total_questions,
   'status',case when not good.ok then 'blocked' when t.submitted_at is not null and r.manifest_id is not null then 'submitted'
     when t.submitted_at is not null then 'unavailable' when t.expires_at<=clock_timestamp() then 'expired' else 'open' end,
   'score',case when good.ok and t.submitted_at is not null then r.summary->'score' end,
   'maximum_marks',case when good.ok and t.submitted_at is not null then r.summary->'maximum_marks' end,
   'correct_count',case when good.ok and t.submitted_at is not null then r.summary->'correct_count' end,
   'wrong_count',case when good.ok and t.submitted_at is not null then r.summary->'wrong_count' end,
   'unanswered_count',case when good.ok and t.submitted_at is not null then r.summary->'unanswered_count' end) row_data
  from public.test_sessions t join eib_private.delivery_manifests m on m.channel='premium' and m.scope_id=t.id
  left join eib_private.practice_results r on r.manifest_id=m.id
  cross join lateral (select count(*)>0 and bool_and(f.reference_id is not null and rel.candidate_id is not null and v.candidate_id is not null and f.revoked_at is null and rel.revoked_at is null and rel.channel='premium'
     and v.verdict='pass' and v.reviewer<>c.created_by and v.reviewer<>rel.approved_by) ok
    from eib_private.delivery_items i join eib_private.candidates c on c.id=i.candidate_id
    left join eib_private.source_approvals f on f.reference_id=c.reference_id
    left join eib_private.releases rel on rel.candidate_id=c.id left join eib_private.reviews v on v.candidate_id=c.id
    where i.manifest_id=m.id) good
  where t.user_id=u and t.session_type='eib_pyq'
  order by t.started_at desc,t.id limit p_limit offset p_offset
 ) x;
 return result;
end $$;
revoke all on function public.eib_premium_history(int,int) from public,anon,authenticated;
grant execute on function public.eib_premium_history(int,int) to authenticated;
commit;
