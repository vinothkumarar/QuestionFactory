// Allow only the explicitly configured staging portal origin. No wildcard,
// no credential cookies, no untrusted origin reflection.
export function exactOriginCors(handle,allowedOrigin){
  const u=new URL(allowedOrigin);
  if(u.protocol!=='https:'||u.origin!==allowedOrigin||u.username||u.password)throw Error('Invalid staging origin');
  return async request=>{
    const origin=request.headers.get('origin');
    if(origin&&origin!==allowedOrigin)return new Response(null,{status:403});
    const headers={'access-control-allow-origin':allowedOrigin,'vary':'Origin',
      'access-control-allow-methods':'POST, OPTIONS','access-control-allow-headers':'authorization, apikey, content-type, x-client-info',
      'cache-control':'no-store'};
    if(request.method==='OPTIONS')return origin===allowedOrigin?new Response(null,{status:204,headers}):new Response(null,{status:403});
    const response=await handle(request);
    const merged=new Headers(response.headers);
    if(origin===allowedOrigin)for(const [k,v] of Object.entries(headers))merged.set(k,v);
    return new Response(response.body,{status:response.status,headers:merged});
  };
}
