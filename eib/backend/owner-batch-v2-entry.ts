import { createOwnerBatchV2 } from "./owner-batch-v2.mjs";
import { exactOriginCors } from "./cors.mjs";
// Supabase injects these existing project secrets server-side.
Deno.serve(exactOriginCors(createOwnerBatchV2({
 url: Deno.env.get("SUPABASE_URL"),
 anonKey: Deno.env.get("SUPABASE_ANON_KEY"),
 serviceKey: Deno.env.get("SUPABASE_SERVICE_ROLE_KEY"),
}), "https://exam-hub.in"));
