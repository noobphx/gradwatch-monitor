import {authorize, deny, protect} from "../auth.js";

export async function onRequest({request,env:e}){
 try{
  const refusal=await authorize(request,e);
  if(refusal)return refusal;
  const url=new URL(request.url);
  if(request.method!=="GET" || url.pathname!=="/data" || url.search)return deny();
  if(e.LIVE===undefined || e.LIVE==="no")return protect(Response.json({probe:true}));
  if(e.LIVE!=="yes")return deny();
  if(typeof e.READ_TOKEN!=="string" || !e.READ_TOKEN || !/^[\w-]+\/[\w.-]+$/.test(e.STATE_REPO))return deny();
  const api="https://api.github.com/repos/"+e.STATE_REPO;
  const get=path=>fetch(api+path,{redirect:"manual",cache:"no-store",headers:{Authorization:"Bearer "+e.READ_TOKEN,Accept:"application/vnd.github.raw+json","User-Agent":"MonitorReader"}});
  const meta=await get("");
  if(!meta.ok || (await meta.json()).private!==true)return deny();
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
  return protect(Response.json(report));
 }catch{return deny()}
}

