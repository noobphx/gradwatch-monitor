const $=s=>document.querySelector(s);
function el(parent,tag,text,url){
 const n=document.createElement(tag);n.textContent=text||"";
 if(url&&/^https?:\/\//i.test(url)){n.href=url;n.target="_blank";n.rel="noreferrer"}
 parent.append(n);return n
}
$("#reload").onclick=()=>location.reload();
function show(d){
 if(d.probe){$("#stamp").textContent="身份验证通过 · 尚未连接数据";return}
 const rows=Object.values(d.sources),bad=s=>!!s.error;
 $("#stamp").textContent="日本时间 "+d.time+"　·　未检出只代表已检查的来源。年度识别和差异摘录须核对原件。";
 for(const t of [new Set(d.cards.map(x=>x.school)).size+" 校",d.cards.length+" 路线",rows.length+" 来源",rows.filter(bad).length+" 异常",d.alerts.length+" 已核验事件"])el($("#stats"),"strong",t);
 const log=el($("#log"),"details");el(log,"summary","最近候选与异常记录");
 for(const e of d.events.slice().reverse())el(log,"p",e.time+" "+e.ids.join(",")+" "+e.title);
 for(const [u,s] of Object.entries(d.sources))if(bad(s))el(log,"p",u+" · "+s.error);
 function draw(){
  const list=$("section");list.replaceChildren();
  for(const r of d.cards){
   const n=r.urls.filter(u=>bad(d.sources[u])).length,f=$("#filter").value;
   if((f==="有异常"?!n:f!=="全部状态"&&f!==r.status)||![r.id,r.school,r.course,r.exam].join(" ").includes($("#q").value.trim()))continue;
   const item=el(list,"details"),summary=el(item,"summary");
   el(summary,"b",r.status+(n?" · 异常 "+n:""));el(summary,"strong",r.school+"　"+r.id+"　"+r.course);
   el(summary,"small",r.exam+" · "+r.season+" · "+r.target+" · 建议检查 "+(r.date||"待定"));
   item.ontoggle=()=>{
    if(!item.open||item.children.length>1)return;
    for(const u of r.urls){
     const s=d.sources[u],a=el(item,"article");el(a,"a",u,u);el(a,"small","检查 "+s.time+" · "+(s.kind||"未读取"));
     if(s.error)el(a,"em",s.error);
     for(const v of s.versions.slice().reverse()){
      const ver=el(a,"details");el(ver,"summary",v.year+" · "+v.time+" · "+v.tags.join(" / "));
      el(ver,"a","官网原件（当前版本）",v.final);el(ver,"small","SHA256 "+v.hash+" · 私有档案 "+v.file);
      if(v.compare)el(ver,"small","对照 "+v.compare);
      for(const [k,diff] of Object.entries(v.changes||{})){
       el(ver,"strong",k);
       for(const [side,tag] of [["before","del"],["after","ins"]])for(const [p,l] of diff[side])el(el(ver,"div"),tag,"p"+p+" "+l);
      }
      for(const [k,lines] of Object.entries(v.evidence||{})){
       const g=el(ver,"details");el(g,"summary",k+" · 原文");
       for(const [p,l] of lines)el(g,"div","p"+p+" "+l)
      }
     }
    }
   }
  }
  $("#count").textContent=list.children.length+" 条";
 }
 $("#filter").onchange=$("#q").oninput=draw;draw()
}
fetch("/data",{cache:"no-store",redirect:"error"}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(show).catch(()=>$("#stamp").textContent="数据受保护或暂不可用，请检查登录与服务配置。");
