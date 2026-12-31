-- Disposable synthetic schema only, never deploy.
create table public.subjects(id uuid primary key,subject_name text not null);
create table public.units(id uuid primary key,subject_id uuid not null references public.subjects);
create table public.chapters(id uuid primary key,unit_id uuid not null references public.units);
alter table public.subtopics add column chapter_id uuid references public.chapters;
create table public.exams(id uuid primary key,code text not null,exam_name text not null);
create table public.examhub_exam_subject_scope(exam_id uuid references public.exams,subject_id uuid references public.subjects,primary key(exam_id,subject_id));
alter table public.questions add column subject_id uuid references public.subjects,
 add column subtopic_id uuid references public.subtopics,add column status text,add column question_type text;
create function public.examhub_question_matches_exam(p_question_id uuid,p_exam_name text) returns boolean
 language sql stable security definer set search_path='' as $$
 select exists(select 1 from public.questions q join public.subtopics st on st.id=q.subtopic_id and st.is_master_active
 join public.examhub_exam_subject_scope m on m.subject_id=q.subject_id join public.exams e on e.id=m.exam_id
 where q.id=p_question_id and (lower(btrim(e.exam_name))=lower(btrim(p_exam_name)) or lower(btrim(e.code))=lower(btrim(p_exam_name))))
$$;
