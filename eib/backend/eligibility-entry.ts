// Separate future staging-only Edge entrypoint. No service role key required.
import { createEligibilityHandler } from "./eligibility.mjs";
import { exactOriginCors } from "./cors.mjs";
const url=Deno.env.get("SUPABASE_URL");
const anonKey=Deno.env.get("SUPABASE_ANON_KEY");
const origin=Deno.env.get("EIB_STAGING_PORTAL_ORIGIN");
if(!url||!anonKey||!origin)throw Error("Missing server configuration");
Deno.serve(exactOriginCors(createEligibilityHandler({url,anonKey}),origin));
