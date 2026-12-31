const deny=()=>new Response("Denied",{status:403,headers:{"Cache-Control":"private, no-store"}});
const bytes=s=>Uint8Array.from(atob(s.replace(/-/g,"+").replace(/_/g,"/")),c=>c.charCodeAt(0));
const parse=s=>JSON.parse(new TextDecoder().decode(bytes(s)));
export async function onRequest({request,env:e}){
 try{
  if(request.method!=="GET" || new URL(request.url).host!==e.HOST || !/^[a-z0-9-]+\.cloudflareaccess\.com$/.test(e.TEAM)|| !e.AUD || !e.EMAIL)return deny();
  const parts=request.headers.get("Cf-Access-Jwt-Assertion").split(".");
  if(parts.length!==3)return deny();
  const [a,b,c]=parts,head=parse(a),claims=parse(b),now=Date.now()/1000;
  if(head.alg!=="RS256" || claims.iss!=="https://"+e.TEAM || !Array.isArray(claims.aud)||!claims.aud.includes(e.AUD)||!(claims.exp>now)||claims.nbf>now||claims.email!==e.EMAIL)return deny();
  const keys=await (await fetch(claims.iss+"/cdn-cgi/access/certs",{redirect:"error"})).json();
  const jwk=keys.keys.find(k=>k.kid===head.kid && k.kty==="RSA");
  const key=await crypto.subtle.importKey("jwk",jwk,{name:"RSASSA-PKCS1-v1_5",hash:"SHA-256"},false,["verify"]);
  if(!await crypto.subtle.verify("RSASSA-PKCS1-v1_5",key,bytes(c),new TextEncoder().encode(a+"."+b)))return deny();
  if(e.LIVE!=="yes")return Response.json({probe:true},{headers:{"Cache-Control":"no-store"}});
  if(!e.READ_TOKEN || !/^[\w-]+\/[\w.-]+$/.test(e.STATE_REPO))return deny();
  const api="https://api.github.com/repos/"+e.STATE_REPO;
  const get=path=>fetch(api+path,{redirect:"error",cache:"no-store",headers:{Authorization:"Bearer "+e.READ_TOKEN,Accept:"application/vnd.github.raw+json","User-Agent":"MonitorReader"}});
  if((await (await get("")).json()).private!==true)return deny();
  const result=await get("/contents/dashboard.json?ref=main");
  if(!result.ok)return deny();
  const tick=await get("/contents/ticks.json?ref=main");
  if(!tick.ok)return deny();
  const report=await result.json(),live=await tick.json();
  report.time=live.time;
  for(const source of Object.values(report.sources)){
   const stamp=live.ticks[source.key]?.[0];
   source.time=stamp?new Date(stamp*1000).toLocaleString("zh-CN",{timeZone:"Asia/Tokyo"}):"待刷新";
  }
  return new Response(JSON.stringify(report),{headers:{"Content-Type":"application/json; charset=utf-8","Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff","Cross-Origin-Resource-Policy":"same-origin"}});
 }catch{return deny()}
}
