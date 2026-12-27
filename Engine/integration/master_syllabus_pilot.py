"""ExamHub master-driven five-question pilot.

Uses the live canonical Supabase Master Syllabus and OpenAI to generate a
small S1 draft batch. Does not modify the legacy Question Factory engine.
"""
import json
from difflib import SequenceMatcher
import os
import re
import sys
import urllib.parse
import urllib.request
import urllib.error
import uuid
from pathlib import Path
from Engine.integration.cire_catalog_store import upsert_chain
from Engine.integration.qp_discovery import register_possibility, record_outcome, coverage as qp_coverage
from openai import OpenAI
from Engine.models.generated_question_model import GeneratedQuestionModel
from Engine.quality.option_validator import OptionValidator
from Engine.quality.semantic_validator import SemanticValidator
from Engine.quality.difficulty_validator import DifficultyValidator
from Engine.quality.archetype_validator import ArchetypeValidator
from Engine.integration.independent_answer_review import verify_questions
from Engine.integration.biology_neet_profile import biology_neet_context
from Engine.integration.reasoning_uniqueness import find_reasoning_duplicates
from catalog_generator.candidate_format import normalize_reasoning_metadata, missing_or_invalid_fields, option_errors
from catalog_generator.answer_option_balance import balance_answer_position
from catalog_generator.catalog_reader import open_read_with_retry

def main():
    base=os.environ["SUPABASE_URL"].rstrip("/")
    key=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    code=os.environ.get("MASTER_SUBTOPIC_CODE","A1_CH1_ST1")
    count=int(os.environ.get("QUESTION_COUNT","5"))
    level=os.environ.get("QUESTION_DIFFICULTY","S1").strip().upper()
    generation_mode=os.environ.get("CATALOG_GENERATION_MODE","coverage").strip().lower()
    if generation_mode not in ("coverage","practice"):
        raise ValueError("CATALOG_GENERATION_MODE must be coverage or practice")
    level_to_db={"S1":"S1","S2":"S2","S3":"S3","S4":"S4"}
    if level not in level_to_db:
        raise ValueError("QUESTION_DIFFICULTY must be S1, S2, S3 or S4")
    level_guidance={"S1":"direct concept application, one clear inference",
                    "S2":"standard application, two linked reasoning steps",
                    "S3":"advanced multi-step reasoning and synthesis",
                    "S4":"non-routine expert reasoning with a genuinely demanding insight"}
    if generation_mode=="practice" and os.environ.get("CATALOG_GUIDED","false").lower() not in ("1","true","yes"):
        raise ValueError("Practice-depth requires catalog-guided provenance")
    if not 1<=count<=20 or not re.fullmatch(r"[ABCPU][0-9]+_CH[0-9]+_ST[0-9]+",code):
        raise ValueError("Invalid pilot inputs")
    # Validate legacy JWT role without exposing the secret.
    if key.count(".")==2:
        import base64
        part=key.split(".")[1]
        claims=json.loads(base64.urlsafe_b64decode(part+"="*(-len(part)%4)))
        if claims.get("role")!="service_role":
            raise RuntimeError("GitHub SUPABASE_SERVICE_ROLE_KEY is not a service_role key; replace the secret, do not weaken RLS.")
    headers={"apikey":key,"Authorization":"Bearer "+key,"Content-Type":"application/json"}
    def api(path,method="GET",payload=None):
        req=urllib.request.Request(base+"/rest/v1/"+path,headers={**headers,**({"Prefer":"return=representation"} if method=="POST" else {})},data=None if payload is None else json.dumps(payload).encode(),method=method)
        try:
            opener = open_read_with_retry if method == "GET" else urllib.request.urlopen
            with opener(req,timeout=45) as resp:
                return json.loads(resp.read() or b"[]")
        except urllib.error.HTTPError as exc:
            detail=exc.read().decode("utf-8",errors="replace")[:1200]
            raise RuntimeError(f"Supabase REST {method} {path.split('?')[0]} HTTP {exc.code}: {detail}") from exc
    def get_one(table, column, value, select):
        rows=api(table+"?"+column+"=eq."+urllib.parse.quote(str(value),safe="")+"&select="+select)
        if not isinstance(rows,list) or len(rows)!=1:
            raise RuntimeError("Master lookup failed for "+table+" ("+column+")")
        return rows[0]
    # Explicit FK traversal avoids fragile nested REST embedding.
    st=get_one("master_active_subtopics","code",code,"id,code,subtopic_name,chapter_id")
    ch=get_one("chapters","id",st["chapter_id"],"id,code,chapter_name,unit_id")
    unit=get_one("units","id",ch["unit_id"],"id,code,unit_name,subject_id")
    try:
        subj=get_one("subjects","id",unit["subject_id"],"id,subject_name")
    except RuntimeError as exc:
        raise RuntimeError("Subject inaccessible: verify GitHub SUPABASE_SERVICE_ROLE_KEY uses the real service_role/secret key for the SUPABASE_URL project. Do not change RLS.") from exc
    if not all([st["subtopic_name"],ch["chapter_name"],unit["unit_name"],subj["subject_name"]]):
        raise RuntimeError("Master syllabus names incomplete")
    biology = str(subj["subject_name"]).strip().casefold() == "biology"
    if biology:
        level_guidance.update({"S1":"foundational biological fact, identification or direct concept","S2":"standard biological classification, comparison or mechanism","S3":"biological statement evaluation, data interpretation or application","S4":"non-routine syllabus-level biological reasoning and evidence synthesis"})
    print("MASTER VERIFIED:",subj["subject_name"],unit["code"],ch["code"],st["code"],flush=True)
    # Load the complete canonical-subtopic bank BEFORE generation.
    # This is the only duplicate-comparison scope, regardless of exam mappings.
    existing=[]
    for page in range(100):
        batch=api("questions?subtopic_id=eq."+st["id"]+"&select=question_text,concept_tested,question_archetype,correct_option,status&order=id.asc&limit=1000&offset="+str(page*1000))
        existing.extend(batch)
        if len(batch)<1000:
            break
    else:
        raise RuntimeError("Duplicate scan exceeded 100000 existing questions")
    print(json.dumps({"existing_subtopic_questions":len(existing),"subtopic":code}),flush=True)
    # Include only ACTIVE questions in answer-position balancing. Updated after
    # each candidate; AUTO sub-batches reload the count independently.
    from collections import Counter
    answer_position_counts=Counter(str(row.get("correct_option") or "").strip().upper()
       for row in existing if str(row.get("status") or "").lower()=="active"
       and str(row.get("correct_option") or "").strip().upper() in "ABCD")
    # Dynamic CIRE coverage uses only previously accepted canonical-subtopic
    # question metadata. No extra model call or up-front catalog generation.
    from collections import Counter
    concept_counts=Counter((row.get("concept_tested") or "").strip().casefold()
                           for row in existing if (row.get("concept_tested") or "").strip())
    archetype_counts=Counter((row.get("question_archetype") or "").strip().casefold()
                             for row in existing if (row.get("question_archetype") or "").strip())
    coverage={"concepts":dict(concept_counts.most_common(50)),
              "archetypes":dict(archetype_counts.most_common(50))}
    print(json.dumps({"cire_coverage":coverage,"subtopic":code},ensure_ascii=False),flush=True)
    catalog_path=Path("Engine/catalog/cire/master")/(code+".json")
    if catalog_path.exists():
        print(json.dumps({"qp_discovery_coverage":qp_coverage(catalog_path)},ensure_ascii=False),flush=True)
    # Zero-Loss holding queue for generated candidates rejected by quality checks.
    rejected_hold={"saved":0,"failed":0,"skipped_dry_run":0}
    run_id=(os.environ.get("GITHUB_RUN_ID") or "local_"+uuid.uuid4().hex)+"_attempt_"+os.environ.get("GITHUB_RUN_ATTEMPT","1")
    # Each bounded AUTO batch is a new process in the same GitHub run.
    # Namespacing its rejected candidates prevents unique-key collisions.
    batch_id=os.environ.get("CATALOG_BATCH_ID","").strip()
    if batch_id:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",batch_id):
            raise ValueError("Invalid catalog batch identifier")
        run_id += "_batch_"+batch_id
    dry_run=os.environ.get("DRY_RUN","false").lower() in ("1","true","yes")
    def retain_rejected(candidate,kind,reason,attempt,index):
        raw=candidate if isinstance(candidate,dict) else {"raw_candidate":candidate}
        sanitized={k:v for k,v in raw.items() if not str(k).startswith("_")}
        target=raw.get("_catalog_target") if isinstance(raw.get("_catalog_target"),dict) else {}
        row={"subtopic_id":st["id"],"subtopic_code":code,"difficulty":level,
             "candidate":sanitized,"rejection_type":kind,"rejection_reason":str(reason)[:3000] or kind,
             "source_run_id":run_id,"candidate_key":f"{attempt}:{index}",
             "attempt":attempt,"candidate_index":index,
             "catalog_concept_id":raw.get("catalog_concept_id") or target.get("concept_id"),
             "catalog_qp_id":raw.get("catalog_qp_id") or target.get("qp_id"),
             "catalog_archetype_id":raw.get("catalog_archetype_id") or (target.get("archetype_ids") or [None])[0],
             "catalog_possibility_id":raw.get("catalog_possibility_id") or target.get("possibility_id")}
        if dry_run:
            rejected_hold["skipped_dry_run"]+=1
            return
        try:
            api("question_dup","POST",row)
            rejected_hold["saved"]+=1
        except Exception as exc:
            rejected_hold["failed"]+=1
            # Recovery artifact: no AI regeneration required to restore this rejected candidate.
            with Path("question_dup_recovery.jsonl").open("a",encoding="utf-8") as out:
                out.write(json.dumps({"row":row,"save_error":str(exc)[:500]},ensure_ascii=False,default=str)+chr(10))
            print(json.dumps({"question_dup_save_failed":str(exc)[:200],"candidate_key":row["candidate_key"]}),flush=True)
    client=OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=float(os.environ.get("OPENAI_TIMEOUT_SECONDS", "90")), max_retries=1)
    print(json.dumps({"progress": "api_client_ready", "request_timeout_seconds": float(os.environ.get("OPENAI_TIMEOUT_SECONDS", "90")), "api_retries": 1}), flush=True)
    prompt=f"""Generate exactly {count} original {level} ({level_guidance[level]}) multiple-choice questions for the verified Master Syllabus:
Subject: {subj['subject_name']}
Unit: {unit['unit_name']}
Chapter: {ch['chapter_name']}
Subtopic: {st['subtopic_name']}
Use varied scenarios strictly relevant to the named subtopic. Do not force percentage questions unless the subtopic requires percentages. Prefer Indian educational contexts and INR (₹) for money.
Existing questions in this SAME canonical subtopic (avoid exact or superficial copies; a shared law alone is not duplication):
{json.dumps([row["question_text"] for row in existing], ensure_ascii=False)}
For EACH proposed question, first plan internally:
- CONCEPT: the specific knowledge relationship being tested, not merely the chapter title.
- QP (question pattern): the precise givens-to-unknown structure and solution pathway.
- ARCHETYPE: the broad reasoning presentation (e.g. reverse inference, comparison, multi-step deduction, application).
Diversify CONCEPT and QP selections across this batch. Prefer underrepresented concepts and
reasoning structures relative to the existing canonical-subtopic questions above. Do not
force an artificial concept when the syllabus scope is narrow. An archetype label alone
does not make a repeated problem unique.
Current canonical-subtopic coverage (historical labels are approximate, not formal catalog IDs):\n{json.dumps(coverage, ensure_ascii=False)}\nPrefer meaningful gaps, without inventing artificial distinctions.\nFollow the chosen CIRE possibility and its actual academic task. Sharing a concept, law or
formula does NOT make questions duplicates. A meaningful practice variant can use the same formula and solution steps if the numerical
givens actually change the calculation and produce a correctly verified answer, or if the
unknown, constraints, representation or required inference meaningfully differ. Merely
changing names, setting, wording or units with unchanged underlying values and answer
is a superficial copy. Reject superficial copies; never fabricate reasoning. Preserve full academic correctness and catalog traceability.
Each must have exactly four distinct, plausible options, one mathematically correct option, an exact answer text matching that option, and a clear worked explanation. No duplicate questions. Do not include markdown.
Return ONLY a JSON array of objects with keys question_text, option_a, option_b, option_c, option_d, correct_option (A/B/C/D), answer, explanation, concept_tested, concept_definition, question_pattern, question_archetype, possibility_givens, possibility_unknown, possibility_reasoning_steps. Each field must be a nonempty string. For possibility_givens and possibility_reasoning_steps, if you accidentally produce structured JSON it will be normalized only when semantically safe. For the possibility fields describe the given information, target unknown and reasoning pathway. Avoid cosmetic variants. IMPORTANT: question_archetype must be one nonempty STRING, not a list.\nThe question_pattern must describe the actual givens-to-unknown relationship, not a generic label.
"""
    if biology:
        prompt = prompt.replace("one mathematically correct option", "one biologically correct or best option").replace("a clear worked explanation", "a concise biologically accurate explanation")
        prompt += "\n" + " BIOLOGY / NEET academic profile (apply only to Biology; this overrides generic mathematical examples, not the quality requirements): use the exact canonical subtopic and established NCERT Class XI/XII syllabus-level biology, without pretending a textbook passage has been fetched or verified. S1: factual recall, terminology, direct identification or direct concept; S2: compare, classify, connect structure/function or explain a standard mechanism; S3: evaluate multiple statements, interpret defined data, sequence mechanisms, apply inheritance or synthesize related facts; S4: genuinely demanding inference from in-scope evidence, unfamiliar but syllabus-level scenarios, complex mechanism or genetic reasoning. Difficulty depends on reasoning, not length, number of statements or format. Search for meaningful direct MCQ, statement evaluation, assertion/reason, matching, sequence, fill/incorrect selection, and appropriate diagram/data interpretation patterns, only where academically justified. All assessed answers must remain four-option single-best-choice. Do not force numerical calculations, artificial S4, or advanced university knowledge. Distinguish biological facts, conditions and exceptions precisely; no invented facts or purported NCERT quotes. For a genuinely image-dependent possibility, record it as a separate coverage gap needing a verified visual asset; do not manufacture a text-only surrogate or reference a missing figure. Preserve text-only graph/table interpretations when all required data are given explicitly. Biology quality gate: never describe growth or reproduction as universal defining properties of individual living organisms; distinguish dormancy, sterility, external accretion, cell-free metabolic reactions and host-dependent acellular viruses. Do not confuse individual response with inherited evolutionary adaptation. For heart conduction, P wave is atrial depolarization; PR interval includes atrial-to-ventricular conduction and AV nodal delay, not AV delay alone; use supplied simplified physiological assumptions, avoid clinical ECG diagnoses, multi-lead analysis, pharmacology or unsupported escape-rhythm predictions. For genetics, state complete dominance, independent assortment where relevant, equal segregation and random fertilisation, and distinguish filial generations from generic offspring. S4 may use inverse inference, conditional probability, constrained scenarios or evidence integration within the named ST; never import linkage, pedigrees, epistasis or clinical material belonging to sibling STs merely to create S4. Check semantic sibling overlap, not just literal matching; keep directly assessed biological reasoning within the ST. If no defensible S4 exists, explicitly record not justified instead of requiring it. Never convert an image-dependent task into a misleading text-only one; verified original diagram templates must be linked and independently checked before publication." + "\nGenerate a question only if fully answerable with its text and options. No references to unseen figures, diagrams, charts or images. For matching and sequences give all labelled items and unique permutations as the four options; for assertion/reason give the conventional four truth/explanation choices. For multi-statement items explicitly identify which statements are correct and why in the explanation. Do not assume a format automatically makes a question more difficult.\n"
        prompt += biology_neet_context(code)
    catalog_guided=os.environ.get("CATALOG_GUIDED", "false").lower() in ("true", "1", "yes")
    if catalog_guided:
        from catalog_generator.catalog_selection import (
            build_catalog_guidance, select_targets, check_target_identity,
            verify_target_semantics, load_saved_catalog_coverage, assess_saturation,
            assert_legacy_reconciled,
        )
        guidance=build_catalog_guidance(code,level)
        # Do not generate while any existing question lacks a current reasoning match assessment.
        assert_legacy_reconciled(code,url=base,key=key)
        saved_counts=load_saved_catalog_coverage(code,url=base,key=key)
        saturation=assess_saturation(guidance,saved_counts)
        print(json.dumps({"catalog_coverage":saturation,
                          "used_possibilities":dict(saved_counts)},ensure_ascii=False),flush=True)
        requested_possibility=os.environ.get("CATALOG_TARGET_POSSIBILITY_ID","").strip()
        if requested_possibility:
            if count != 1:
                raise ValueError("Explicit catalog target requires exactly one question")
            possible=[p for p in guidance["possibilities"] if p["possibility_id"]==requested_possibility
                      and p.get("difficulty")==level and len(p.get("archetype_ids",[]))==1]
            if len(possible)!=1:
                raise ValueError("Requested catalog possibility is not valid at selected difficulty")
            if generation_mode=="coverage" and saved_counts.get(requested_possibility,0):
                raise ValueError('Requested CIRE possibility is already covered by an existing question')
            if generation_mode=="practice" and not saved_counts.get(requested_possibility,0):
                raise ValueError('Practice-depth mode requires a previously covered CIRE possibility')
            targets=possible
        else:
            targets=select_targets(guidance,count,saved_counts,generation_mode=generation_mode)
        # One distinct target per generated question; never pad a request with repeats.
        if len(targets)<count:
            print(json.dumps({'coverage_target_adjustment':{'requested':count,'uncovered_selected':len(targets)}}),flush=True)
            original=count
            count=len(targets)
            prompt=prompt.replace('Generate exactly '+str(original),'Generate exactly '+str(count))
        pending_targets=list(enumerate(targets))
        prompt += ("\\nCatalog-guided mode: each generated question MUST follow the "
                   "corresponding numbered catalog target exactly. Return the four "
                   "string fields catalog_concept_id, catalog_qp_id, "
                   "catalog_archetype_id and catalog_possibility_id, with exact "
                   "existing IDs from its numbered target. No invented IDs. "
                   "Do not simply copy the catalog example; produce a new "
                   "valid question with the same reasoning pathway.\\n")
        print(json.dumps({"catalog_guided": True,
                          "generation_mode":generation_mode,
                          "catalog_possibilities": len(guidance["possibilities"]),
                          "subtopic": code}), flush=True)
    from Engine.integration import visual_question_engine as visuals
    if catalog_guided and generation_mode=="coverage" and any(visuals.registered(t) for _,t in pending_targets):
        for _,t in pending_targets:
            if visuals.registered(t):
                visuals.candidate(t,subj["subject_name"])
        # Read-only and before generation/review API calls, so unavailable
        # infrastructure cannot consume credits on a visual we cannot save.
        visuals.validate_bucket(base,key)
    max_attempts=int(os.environ.get("UNIQUENESS_MAX_ATTEMPTS","3"))
    if not 1<=max_attempts<=5:
        raise ValueError("UNIQUENESS_MAX_ATTEMPTS must be between 1 and 5")
    if catalog_guided:
        max_attempts=min(max_attempts,3)
        if generation_mode=="coverage" and pending_targets and all(visuals.registered(t) for _,t in pending_targets):
            # Deterministic content cannot improve by repeating the same paid review.
            max_attempts=1
    accepted_questions=[]
    accepted_candidate_history=[]
    metrics={"difficulty":level,"generated_candidates":0,"format_rejected":0,"duplicates_rejected":0,"answer_rejected":0,"catalog_rejected":0,"validator_rejected":0,"attempts":0}
    feedback=""
    previously_rejected=[]
    for attempt in range(1,max_attempts+1):
        needed=len(pending_targets) if catalog_guided else count-len(accepted_questions)
        if needed==0:
            break
        generation_prompt=prompt.replace("Generate exactly "+str(count), "Generate exactly "+str(needed))
        generation_prompt += (
            "\\nAlready accepted questions in this batch; do not repeat their reasoning: "
            +json.dumps([q["question_text"] for q in accepted_questions],ensure_ascii=False)
            +feedback
            + ("\nPrevious rejected questions from this run (DO NOT repeat their actual substantive givens, unknown and calculation; changing a city or labels is insufficient): "
               +json.dumps(previously_rejected[-12:],ensure_ascii=False) if previously_rejected else "")
        )
        if catalog_guided:
            numbered=[{"slot":slot+1,"concept_id":t["concept_id"],
                       "concept":t["concept"],"qp_id":t["qp_id"],"qp":t["qp"],
                       "archetype_id":t["archetype_ids"][0] if len(t["archetype_ids"])==1 else None,
                       "archetype":t["archetypes"],"possibility_id":t["possibility_id"],
                       "givens":t["givens"],"unknown":t["unknown"],
                       "reasoning_steps":t["reasoning_steps"]} for slot,t in pending_targets]
            generation_prompt += ("\\nReturn one question per ordered target, in the "
                "SAME ORDER with exact matching catalog IDs. Meaningful numerical practice "
                "variants require changed substantive givens and a verified corresponding "
                "answer; changing only context, names or prose is not sufficient. "
                "Explicitly inspect prior rejected questions and the existing question bank, "
                "and choose a numerically or conceptually different task with independently "
                "verified calculations. Never reuse the exact same masses and separation "
                "or just restate the same answer in numerical form. "
                "Do not introduce auxiliary thermodynamic models, equilibrium corrections, "
                "new variables, extra measurement inference, or multi-stage inverse problems "
                "unless explicitly required by the assigned possibility. "
                "Extra complexity does NOT increase S4 relevance. "
                "The decisive inference chain must match the supplied reasoning_steps; "
                "change substantive givens, not the required unknown or core solution path. "
                "Before returning, remove any question steps outside the assigned target. "
                "Explicitly state academically necessary assumptions (e.g. ideal-gas behavior where used); do not add unrelated models. "
                "If a target cannot produce a valid question within the saved CIRE scope, "
                "return a clearly invalid candidate for that target rather than fabricating "
                "reasoning or switching paths. TARGETS: "
                +json.dumps(numbered,ensure_ascii=False))
        if biology:
            generation_prompt += "\nBiology-specific override: numerical-practice, physical masses, gas-law and thermodynamic examples above apply only if biologically relevant. Follow the assigned biology path and verify exact terminology, exceptions, mechanisms and inheritance assumptions. Do not generate a question referencing an unseen visual.\n"
        visual_candidates = [visuals.candidate(t,subj["subject_name"]) for _,t in pending_targets] if catalog_guided and generation_mode=="coverage" else []
        if visual_candidates and all(visual_candidates):
            candidates = visual_candidates
            metrics["attempts"]+=1
            print(json.dumps({"progress":"verified_registered_visual_template","requested":needed}),flush=True)
        else:
            print(json.dumps({"progress":"generation_request_started","attempt":attempt,"requested":needed,"accepted":len(accepted_questions),"remaining":count-len(accepted_questions)}),flush=True)
            response=client.responses.create(model=os.environ.get("OPENAI_MODEL","gpt-6.1-sol"),input=generation_prompt)
            print(json.dumps({"progress":"generation_response_received","attempt":attempt,"response_id":response.id}),flush=True)
            raw=response.output_text.strip()
            if raw.startswith("```"):
                raw=re.sub(r"^```(?:json)?\s*|\s*```$","",raw)
            metrics["attempts"]+=1
            try:
                candidates=json.loads(raw)
            except json.JSONDecodeError:
                candidates=None
        if isinstance(candidates,list) and len(candidates)==needed:
            for ix,candidate in enumerate(candidates):
                if visual_candidates and visual_candidates[ix] is not None:
                    candidates[ix]=visual_candidates[ix]
                elif isinstance(candidate,dict):
                    candidate.pop("_biology_visual",None)
                    candidate.pop("_visual_template",None)
        if not isinstance(candidates,list) or len(candidates)!=needed:
            print(json.dumps({"candidate_format_batch_rejected":attempt,"reason":"Invalid JSON or wrong question count"}),flush=True)
            feedback="\nReturn only a valid JSON array with exactly the required number of questions."
            continue
        metrics["generated_candidates"]+=len(candidates)
        structurally_valid=[]
        candidate_locations={id(q):index for index,q in enumerate(candidates) if isinstance(q,dict)}
        for candidate_index,q in enumerate(candidates):
            # Normalize only an unambiguous singleton archetype label; no academic
            # values or answer choices are modified. Other arrays still fail.
            if isinstance(q,dict) and isinstance(q.get("question_archetype"),list):
                labels=q["question_archetype"]
                if len(labels)==1 and isinstance(labels[0],str) and labels[0].strip():
                    q["question_archetype"]=labels[0].strip()
            normalize_reasoning_metadata(q)
            invalid_fields=missing_or_invalid_fields(q)
            if invalid_fields:
                retain_rejected(q,"format_invalid","Invalid or missing fields: "+", ".join(invalid_fields),attempt,candidate_index)
                if isinstance(q,dict):
                    previously_rejected.append({"question_text":q.get("question_text",""),"reason":"Invalid or missing fields: "+", ".join(invalid_fields)})
                continue
            errors=option_errors(q)
            if errors:
                retain_rejected(q,"format_invalid","; ".join(errors),attempt,candidate_index)
                previously_rejected.append({"question_text":q["question_text"],"reason":"; ".join(errors)})
                continue
            if not visuals.marker(q):
                visual_text = str(q.get("question_text", ""))
                if re.search(r"\b(?:given|following|above|below|shown|accompanying)\s+(?:labelled\s+|labeled\s+)?(?:figure|diagram|image|illustration|photograph|graph)\b|\b(?:figure|diagram|image|graph)\s+(?:shown|above|below|given)\b|\b(?:in|from)\s+the\s+(?:figure|diagram|image|graph)\b", visual_text, re.IGNORECASE):
                    retain_rejected(q,"format_invalid","Visual asset required but not attached; image-dependent question cannot be activated",attempt,candidate_index)
                    continue
            if catalog_guided:
                slot,target=pending_targets[candidate_index]
                if not check_target_identity(q,target):
                    metrics["catalog_rejected"]+=1
                    retain_rejected(q,"catalog_mismatch","Question did not match its assigned CIRE target identity",attempt,candidate_index)
                    continue
                q["_catalog_slot"]=slot
                q["_catalog_target"]=target
            structurally_valid.append(q)
        metrics["format_rejected"]+=len(candidates)-len(structurally_valid)
        print(json.dumps({"attempt":attempt,"requested":needed,
                          "format_valid":len(structurally_valid)}),flush=True)
        if structurally_valid:
            # Existing includes ONLY the canonical Master subtopic. Accepted
            # questions are treated as existing to prevent repeat selection.
            comparison_bank=existing+[{"question_text":q["question_text"]} for q in accepted_questions]
            print(json.dumps({"progress":"duplicate_review_started","attempt":attempt,"candidates":len(structurally_valid)}),flush=True)
            decision=find_reasoning_duplicates(client,structurally_valid,comparison_bank,
                            model=(os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL","gpt-6.1-sol")))
            rejected=set(decision["rejected_indices"])
            print(json.dumps({"progress":"duplicate_review_completed","attempt":attempt,"rejected":len(rejected)}),flush=True)
            for rejected_index in rejected:
                candidate=structurally_valid[rejected_index]
                duplicate_reason=decision.get("reason_by_index",{}).get(str(rejected_index),"Reasoning-equivalent to an existing or batch question")
                retain_rejected(candidate,"duplicate","Reasoning uniqueness check: "+duplicate_reason,attempt,candidate_locations[id(candidate)])
                previously_rejected.append({"question_text":candidate["question_text"],"reason":duplicate_reason})
            metrics["duplicates_rejected"]+=len(rejected)
            feedback="\nAvoid these rejected reasoning patterns: "+json.dumps(decision["reasons"],ensure_ascii=False)
            for i,q in enumerate(structurally_valid):
                if i in rejected:
                    continue
                # Independent mathematical verification of each survivor.
                print(json.dumps({"progress":"candidate_review_started","attempt":attempt,"candidate_index":candidate_locations[id(q)],"accepted":len(accepted_questions),"rejected":metrics["duplicates_rejected"]+metrics["answer_rejected"]+metrics["catalog_rejected"]+metrics["format_rejected"]}),flush=True)
                try:
                    verify_questions(client,[visuals.review_payload(q)],subj["subject_name"],ch["chapter_name"],
                        st["subtopic_name"],model=(os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL","gpt-6.1-sol")),
                        **({"subtopic_code":code,"difficulty":q.get("_catalog_target",{}).get("difficulty",level)} if biology else {}))
                except (RuntimeError,ValueError) as exc:
                    metrics["answer_rejected"]+=1
                    retain_rejected(q,"answer_invalid",str(exc),attempt,candidate_locations[id(q)])
                    print(json.dumps({"answer_rejected":i,"reason":str(exc)[:250]}),flush=True)
                    continue
                if catalog_guided:
                    try:
                        q["_catalog_semantic_review"]=verify_target_semantics(
                            client,visuals.review_payload(q),q["_catalog_target"],
                            model=(os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL","gpt-6.1-sol")))
                    except (ValueError,RuntimeError,KeyError) as exc:
                        metrics["catalog_rejected"]+=1
                        retain_rejected(q,"less_relevant",str(exc),attempt,candidate_locations[id(q)])
                        previously_rejected.append({"question_text":q["question_text"][:600],
                                                    "reason":str(exc)[:400],
                                                    "target_possibility_id":q["_catalog_target"]["possibility_id"]})
                        feedback = ("\nPrevious academic catalog-relevance rejection: "
                                    +str(exc)[:400]
                                    +"\nFor the next attempt strictly follow the target givens, unknown and reasoning_steps; remove unrelated extra inferences.")
                        print(json.dumps({"catalog_rejected":i,"reason":str(exc)[:250]}),flush=True)
                        continue
                accepted_questions.append(q)
                print(json.dumps({"progress":"candidate_accepted","attempt":attempt,"accepted":len(accepted_questions),"target":count}),flush=True)
                accepted_candidate_history.append((attempt,candidate_locations[id(q)],q))
            if catalog_guided:
                accepted_slots={q["_catalog_slot"] for q in accepted_questions}
                pending_targets=[(slot,t) for slot,t in pending_targets if slot not in accepted_slots]
            print(json.dumps({"attempt":attempt,"duplicates_rejected":len(rejected),
                "accepted_total":len(accepted_questions),"pending":count-len(accepted_questions)}),flush=True)
    if not accepted_questions:
        if os.environ.get("CATALOG_GUIDED", "false").lower() in ("true", "1", "yes"):
            Path("catalog_generator_run_report.json").write_text(json.dumps({
                "schema_version":1,"subtopic_code":code,"difficulty":level,
                "dry_run":os.environ.get("DRY_RUN","false").lower() in ("1","true","yes"),
                "requested":count,"validated":0,"pending":count,"metrics":metrics,
                "catalog_possibilities_available":len(guidance["possibilities"]),
                "catalog_id_mapping_status":"none_accepted","questions":[],"result":"no_unique_questions"
            },ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"question_dup_hold":rejected_hold}),flush=True)
        print(json.dumps({"result":"no_unique_questions","metrics":metrics,"count":0,"requested":count,
                          "pending":count,"master_subtopic":code}),flush=True)
        return
    questions=accepted_questions
    seen=set()
    records=[]
    catalog_provenance={}
    def normalized_text(value):
        return " ".join(re.findall("[a-z0-9]+",value.casefold()))
    def near_duplicate(a,b):
        a,b=normalized_text(a),normalized_text(b)
        return bool(a and b and (a==b or SequenceMatcher(None,a,b,autojunk=False).ratio()>=0.995))
    validators=(OptionValidator(),SemanticValidator(),DifficultyValidator(),ArchetypeValidator())
    accepted_original_index={id(q):(iteration,idx) for iteration,idx,q in accepted_candidate_history}
    for i,q in enumerate(accepted_questions,1):
        required=("question_text","option_a","option_b","option_c","option_d","correct_option","answer","explanation","concept_tested","question_pattern","question_archetype")
        if any(not isinstance(q.get(f),str) or not q[f].strip() for f in required):
            raise RuntimeError(f"Question {i}: missing required fields")
        # Independent academic review has already passed. Reposition options
        # without rewriting the reviewed question or changing its answer text.
        try:
            placement=balance_answer_position(q,answer_position_counts)
            print(json.dumps({"answer_option_balanced":{"question":i,**placement}}),flush=True)
        except (ValueError,AssertionError) as exc:
            metrics["validator_rejected"]+=1
            saved_attempt,saved_index=accepted_original_index.get(id(q),(0,i))
            retain_rejected(q,"validator_failed","Correct-option balancing: "+str(exc),saved_attempt,saved_index)
            continue
        options=[q["option_"+x] for x in "abcd"]
        if len(set(x.strip().casefold() for x in options))!=4:
            raise RuntimeError(f"Question {i}: duplicate options")
        answer_key=q["correct_option"].strip().upper()
        if answer_key not in "ABCD" or q["answer"].strip()!=q["option_"+answer_key.lower()].strip():
            raise RuntimeError(f"Question {i}: answer mismatch")
        normalized=q["question_text"].strip().casefold()
        if normalized in seen or any(near_duplicate(q["question_text"], previous["question_text"]) for previous in records):
            raise RuntimeError(f"Question {i}: duplicate or near-duplicate within batch")
        seen.add(normalized)
        # Adapt the Supabase payload to the existing Question Factory OS model.
        # Archetype Validator expects a canonical family, while the generated
        # question_archetype is a more specific descriptive subtype.
        model=GeneratedQuestionModel(
            question_code=code+"_Q"+uuid.uuid4().hex[:16].upper(),
            unit_code=unit["code"],chapter_code=ch["code"],subtopic_code=st["code"],
            set_number=1,question_text=q["question_text"],options=options,
            correct_option=answer_key,explanation=q["explanation"],
            difficulty=level_to_db[level],archetype="Computational",
            concept=q["concept_tested"],source_type="AI",
            metadata={"question_pattern":q["question_pattern"],"question_archetype":q["question_archetype"]},
        )
        valid=True
        for validator in validators:
            report=validator.validate(model)
            if not report.passed or report.errors:
                print(json.dumps({"validator_rejected":i,"validator":validator.__class__.__name__,
                                  "errors":str(report.errors)[:300]}),flush=True)
                valid=False
                break
            if report.warnings:
                print(f"QUALITY WARNING question={i} validator={validator.__class__.__name__}: {report.warnings}",flush=True)
        if not valid:
            metrics["validator_rejected"]+=1
            saved_attempt,saved_index=accepted_original_index.get(id(q),(0,i))
            retain_rejected(q,"validator_failed","Final quality validator rejected the candidate",saved_attempt,saved_index)
            continue
        if catalog_guided:
            catalog_provenance[model.question_code]={
                "catalog_concept_id":q["catalog_concept_id"],
                "catalog_qp_id":q["catalog_qp_id"],
                "catalog_archetype_id":q["catalog_archetype_id"],
                "catalog_possibility_id":q["catalog_possibility_id"],
                "catalog_semantic_review":{**q["_catalog_semantic_review"], "source":"GitHub_QuestionFactory"}
            }
        records.append({"question_code":model.question_code,
            "subject_id":subj["id"],"unit_id":unit["id"],"chapter_id":ch["id"],"subtopic_id":st["id"],
            "question_text":q["question_text"],"option_a":q["option_a"],"option_b":q["option_b"],"option_c":q["option_c"],"option_d":q["option_d"],
            "correct_option":answer_key,"answer":q["answer"],"explanation":q["explanation"],
            "concept_tested":q["concept_tested"],"question_archetype":q["question_archetype"],
            "difficulty":level_to_db[level],"set_no":1,"question_type":"Single Correct","source_type":"AI",
            "status":"active","is_verified":False})
        if visuals.marker(q):
            records[-1]["_visual_template"]=visuals.marker(q)

    print(json.dumps({"question_dup_hold":rejected_hold}),flush=True)
    print(json.dumps({"unique_validated":len(records),"requested":count,
                      "pending":count-len(records),"master_subtopic":code}),flush=True)
    # Catalog-guided run artifact for auditable validation. The report is a
    # runner-local file only; the GitHub workflow uploads it as a private artifact.
    # Per-question catalog IDs are intentionally NOT invented: the current
    # engine uses the catalog as prompt guidance but does not persist an
    # authoritative selected possibility_id for each accepted question.
    if os.environ.get("CATALOG_GUIDED", "false").lower() in ("true", "1", "yes"):
        report_file=Path("catalog_generator_run_report.json")
        report={
            "schema_version":1,
            "subtopic_code":code,
            "difficulty":level,
            "dry_run":os.environ.get("DRY_RUN","false").lower() in ("1","true","yes"),
            "requested":count,
            "validated":len(records),
            "pending":count-len(records),
            "metrics":metrics,
            "catalog_possibilities_available":len(guidance["possibilities"]),
            "catalog_id_mapping_status":"id_and_semantics_checked",
            "catalog_id_mapping_note":"Catalog IDs validated against a real catalog path; an independent AI reviewer checked that the question follows its selected reasoning pattern. Not formal academic verification.",
            "questions":[{
                "question_code":r["question_code"],
                "question_text":r["question_text"],
                "options":{k:r["option_"+k] for k in "abcd"},
                "correct_option":r["correct_option"],
                "answer":r["answer"],
                "explanation":r["explanation"],
                "concept_tested":r["concept_tested"],
                "question_archetype":r["question_archetype"],
                "catalog_concept_id":catalog_provenance[r["question_code"]]["catalog_concept_id"],
                "catalog_qp_id":catalog_provenance[r["question_code"]]["catalog_qp_id"],
                "catalog_archetype_id":catalog_provenance[r["question_code"]]["catalog_archetype_id"],
                "catalog_possibility_id":catalog_provenance[r["question_code"]]["catalog_possibility_id"],
                "catalog_semantic_review":catalog_provenance[r["question_code"]]["catalog_semantic_review"],
                "review_status":"AI reviewed and activated; human academic verification not claimed"
            } for r in records]
        }
        report_file.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"catalog_report_written":str(report_file),"question_count":len(records)}),flush=True)
    # All required independent AI and quality checks passed: activate immediately.\n    # is_verified stays false because human academic verification has not occurred.
    if os.environ.get("DRY_RUN","false").lower() in ("1","true","yes"):
        print(json.dumps({"result":"validated_dry_run","metrics":metrics,"count":len(records),"requested":count,"pending":count-len(records),"master_subtopic":code,"question_codes":[q["question_code"] for q in records]}))
        return
    if not records:
        print(json.dumps({"result":"no_valid_drafts","metrics":metrics,"count":0,"requested":count,
                          "pending":count,"master_subtopic":code}),flush=True)
        return
    if catalog_guided:
        # Save the draft AND its exact reviewed CIRE path in a single
        # transaction via the service-role-only Postgres RPC. A failure leaves
        # neither a standalone question nor an orphan provenance row.
        # Deliberately disabled in the current workflow until integration
        # tests and an authenticated admin live-dispatch gate are complete.
        if os.environ.get("CATALOG_LIVE_ENABLED","false").lower() not in ("1","true","yes"):
            raise RuntimeError("Catalog live saving is not enabled. Validate-only remains available.")
        # Commit each accepted question and its provenance as ONE atomic unit.
        # A bad record never rolls back the other accepted records.
        # Report failures with original question codes; replay requires checking existing rows.
        inserted=[]
        save_failures=[]
        for record in records:
            provenance={"subtopic_code":code, **catalog_provenance[record["question_code"]]}
            try:
                payload=dict(record)
                visual=payload.pop("_visual_template",None)
                if visual:
                    payload["question_image_url"]=visuals.upload(base,key,visual)
                    payload["image_required"]=True
                    payload["has_diagram"]=True
                save_rpc=visuals.save_rpc(visual) if visual else "rpc/save_catalog_question_atomic"
                result=api(save_rpc,"POST",{
                    "p_question":payload,"p_provenance":provenance
                })
                if not isinstance(result,dict) or result.get("saved") is not True or not result.get("id"):
                    raise RuntimeError("Invalid atomic save response")
                inserted.append(result)
            except Exception as exc:
                failure={"question_code":record["question_code"],"error":str(exc)[:350]}
                save_failures.append(failure)
                print(json.dumps({"catalog_save_failed":failure}),flush=True)
        # Keep all accepted question texts in the report even when their
        # persistence fails, so a later recovery can reuse them without AI.
        report_path=Path("catalog_generator_run_report.json")
        if report_path.exists():
            report=json.loads(report_path.read_text(encoding="utf-8"))
            saved_codes={q["question_code"] for q in inserted}
            failed_by_code={q["question_code"]:q["error"] for q in save_failures}
            for q in report.get("questions",[]):
                c=q["question_code"]
                q["persistence_status"]="saved" if c in saved_codes else "save_failed"
                if c in failed_by_code:
                    q["persistence_error"]=failed_by_code[c]
            report["persistence"]={"saved":len(inserted),"failed":len(save_failures)}
            report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"catalog_save_summary":{
            "accepted":len(records),"saved":len(inserted),"failed":len(save_failures),
            "failures":save_failures
        }}),flush=True)
        print(json.dumps({"result":"catalog_questions_partially_activated" if save_failures else "catalog_questions_activated","metrics":metrics,
             "count":len(inserted),"requested":count,"pending":count-len(inserted), "save_failures":save_failures,
             "master_subtopic":code,"ids":[q["id"] for q in inserted],
             "possibility_ids":[q["possibility_id"] for q in inserted]}),flush=True)
        if save_failures:
            raise RuntimeError("Atomic save failure; inspect persistence report before retrying")
        return
    inserted=api("questions","POST",records)
    if len(inserted)!=len(records):
        raise RuntimeError("Unexpected insert count")
    # Catalog updates follow successful Supabase insertion, never a dry run.
    # Pair validated records with their original source questions by text.
    source_by_text={q["question_text"]:q for q in accepted_questions}
    for record in records:
        q=source_by_text[record["question_text"]]
        chain=upsert_chain(catalog_path,code,q["concept_tested"],q["concept_definition"],
                           q["question_pattern"],q["question_archetype"])
        possibility=register_possibility(catalog_path,chain["qp_id"],
                     q["possibility_givens"],q["possibility_unknown"],
                     q["possibility_reasoning_steps"],level)
        record_outcome(catalog_path,possibility["id"],question_code=record["question_code"])
    print(json.dumps({"catalog_updated":str(catalog_path),
                      "qp_discovery_coverage":qp_coverage(catalog_path)},ensure_ascii=False),flush=True)
    print(json.dumps({"result":"drafts_inserted","metrics":metrics,"count":len(inserted),"requested":count,
                      "pending":count-len(inserted),"master_subtopic":code,
                      "ids":[q["id"] for q in inserted]}))
if __name__=="__main__":
    try:
        main()
    except Exception as ex:
        print("PILOT FAILED:",type(ex).__name__,str(ex),file=sys.stderr)
        sys.exit(1)


