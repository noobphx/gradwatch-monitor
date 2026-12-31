import {authorize, deny, protect} from "../auth.js";

export async function onRequest({request,env,next}) {
  try {
    const refusal = await authorize(request,env);
    if (refusal) return refusal;
    const path = new URL(request.url).pathname;
    if (path === "/data") return protect(await next());
    // Forward only an allowlisted shell asset. Never pass credentials to storage.
    if (!["/","/index.html","/app.js","/app.css","/favicon.ico"].includes(path)) return deny();
    const clean = new Request(request.url, {method:request.method, headers:{Accept:"*/*"}});
    return protect(await next(clean));
  } catch { return deny(); }
}
