-- DRAFT emergency disable: only after explicit production authorization.
-- Retains EIB data/attempts/audit and never modifies shared AIR-X/CIRE services.
begin;
update eib_private.delivery_control set premium_delivery_enabled=false where singleton;
do $$
begin
 if exists(select 1 from information_schema.columns where table_schema='eib_private'
  and table_name='delivery_control' and column_name='airx_student_delivery_enabled') then
  execute 'update eib_private.delivery_control set airx_student_delivery_enabled=false,airx_draft_bridge_enabled=false where singleton';
 end if;
end $$;
commit;
