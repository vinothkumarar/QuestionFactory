import { createOwnerPilot } from "./owner-pilot.mjs";
import { exactOriginCors } from "./cors.mjs";
// Supabase injects these existing project secrets server-side.
Deno.serve(exactOriginCors(createOwnerPilot({
 url: Deno.env.get("SUPABASE_URL"),
 anonKey: Deno.env.get("SUPABASE_ANON_KEY"),
 serviceKey: Deno.env.get("SUPABASE_SERVICE_ROLE_KEY"),
}), "https://exam-hub.in"));
