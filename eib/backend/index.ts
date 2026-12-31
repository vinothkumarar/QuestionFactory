// Staging Edge entrypoint; not located in auto-deployed supabase/functions.
import { createHandler } from "./handler.mjs";
import { exactOriginCors } from "./cors.mjs";
const required = (name: string) => {
  const value = Deno.env.get(name);
  if (!value) throw new Error("Missing server configuration");
  return value;
};
Deno.serve(exactOriginCors(createHandler({
  url: required("SUPABASE_URL"),
  anonKey: required("SUPABASE_ANON_KEY"),
  serviceKey: required("SUPABASE_SERVICE_ROLE_KEY"),
  adminIds: required("EIB_ADMIN_USER_IDS").split(",").map((id) => id.trim()),
}), required("EIB_STAGING_PORTAL_ORIGIN")));
