-- Disposable fixture only. Existing role remains unchanged, no real user IDs.
begin;
set local role service_role;
do $test$
declare denied boolean:=false;
begin
 if public.eib_admin_pilot('77777777-7777-4777-8777-777777777777','list','{}') is distinct from '[]'::jsonb then raise exception 'read failed';end if;
 begin perform public.eib_admin_pilot('11111111-1111-4111-8111-111111111111','list','{}'); exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'unallowlisted admin allowed';end if;
end $test$;
reset role;
update public.profiles set is_active=false where role='super_admin';
set local role service_role;
do $test$
declare denied boolean:=false;
begin
 begin perform public.eib_admin_pilot('77777777-7777-4777-8777-777777777777','list','{}'); exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'inactive owner allowed';end if;
end $test$;
reset role;
update public.profiles set is_active=true where role='super_admin';
update eib_private.pilot_admin_allowlist set revoked_at=now();
set local role service_role;
do $test$
declare denied boolean:=false;
begin
 begin perform public.eib_admin_pilot('77777777-7777-4777-8777-777777777777','list','{}'); exception when insufficient_privilege then denied:=true;end;
 if not denied then raise exception 'revoked owner allowed';end if;
end $test$;
reset role;
rollback;
