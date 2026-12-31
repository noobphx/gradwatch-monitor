const headers = {
  "Cache-Control": "private, no-store, max-age=0",
  "CDN-Cache-Control": "no-store",
  "Vary": "Authorization",
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY",
  "Cross-Origin-Resource-Policy": "same-origin",
  "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
};

export function protect(response) {
  const out = new Response(response.body, response);
  for (const [k,v] of Object.entries(headers)) out.headers.set(k,v);
  return out;
}

export function deny(challenge=false) {
  const h = new Headers(headers);
  if (challenge) h.set("WWW-Authenticate", 'Basic realm="Monitor", charset="UTF-8"');
  return new Response("Denied", {status:challenge ? 401 : 403, headers:h});
}

function validConfig(user, pass) {
  if (typeof user !== "string" || !/^[A-Za-z0-9._@-]{3,64}$/.test(user) ||
      typeof pass !== "string" || !/^[!-~]{20,128}$/.test(pass)) return false;
  const kinds = [/[A-Z]/,/[a-z]/,/[0-9]/,/[^A-Za-z0-9]/];
  return kinds.filter(re=>re.test(pass)).length >= 3 && new Set(pass).size >= 12 &&
    !pass.toLowerCase().includes(user.toLowerCase()) &&
    !/password|qwerty|123456|abcdef|letmein|changeme/i.test(pass);
}

const digest = text => crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));

// Temporary pre-live build. Never emit any request or binding values.
export async function authorize(request, env) {
  const reject = (stage, challenge=false) => {
    const response = deny(challenge);
    try {
      if (env.LIVE === undefined && env.READ_TOKEN === undefined)
        response.headers.set("X-GW-Check", "p1-" + stage);
    } catch { /* no diagnostics when binding access fails */ }
    return response;
  };
  try {
    const url = new URL(request.url);
    const host = request.headers.get("Host");
    if (url.protocol !== "https:") return reject("S");
    if (!["GET","HEAD"].includes(request.method)) return reject("M");
    if (typeof env.HOST !== "string" || !/^[a-z0-9.-]+$/.test(env.HOST)) return reject("B");
    if (url.host !== env.HOST) return reject("U");
    // A Host authority can explicitly include the HTTPS default port.
    if (host !== null) {
      if (!/^[A-Za-z0-9.-]+(?::443)?$/.test(host)) return reject("H");
      if (host.toLowerCase().replace(/:443$/, "") !== env.HOST) return reject("H");
    }
    if (typeof env.LOGIN_USER !== "string" || typeof env.LOGIN_PASSWORD !== "string" || !env.LOGIN_USER || !env.LOGIN_PASSWORD) return reject("C0");
    if (!validConfig(env.LOGIN_USER,env.LOGIN_PASSWORD)) return reject("C");
    const value = request.headers.get("Authorization") || "";
    if (value.length > 300 || !/^Basic [A-Za-z0-9+/]+={0,2}$/i.test(value)) return reject("A", true);
    const [actual, expected] = await Promise.all([
      digest(value.slice(6)),
      digest(btoa(env.LOGIN_USER + ":" + env.LOGIN_PASSWORD))
    ]);
    if (!crypto.subtle.timingSafeEqual(actual,expected)) return reject("A", true);
    return null;
  } catch { return reject("E"); }
}
