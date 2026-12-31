-- Disposable CI database only; never apply to a Supabase project.
create role anon nologin;
create role authenticated nologin;
create role service_role nologin bypassrls;
create table public.profiles(id uuid primary key, role text not null, is_active boolean not null);
insert into public.profiles values
 ('11111111-1111-4111-8111-111111111111','admin',true),
 ('22222222-2222-4222-8222-222222222222','admin',true),
 ('33333333-3333-4333-8333-333333333333','student',true);
grant select on public.profiles to service_role;
