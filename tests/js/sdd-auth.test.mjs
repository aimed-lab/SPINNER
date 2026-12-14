// The page's sign-in script (src/spinner/web/sdd-auth.js) in a stand-in browser.
// Run: node tests/js/sdd-auth.test.mjs   (Node 18 or later; no packages needed)
import fs from "node:fs";
import vm from "node:vm";
const src = fs.readFileSync(new URL("../../src/spinner/web/sdd-auth.js", import.meta.url), "utf8");
function store(init = {}) { const m = new Map(Object.entries(init)); return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), _m: m }; }
function el() { const e = { children: [], classList: { add() {}, remove() {} }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, append(...c) { this.children.push(...c); }, appendChild(c) { this.children.push(c); }, replaceChildren() { this.children = []; }, remove() { this.removed = true; }, addEventListener(t, f) { this.on = f; }, querySelector() { return null; }, focus() {}, get firstChild() { return this.children[0]; } }; return e; }
async function run(name, { href, session = {}, local = {}, me, token, expect, framedTop = false }) {
  const u = new URL(href);
  const loc = { href, protocol: u.protocol, origin: u.origin, pathname: u.pathname, search: u.search, hash: u.hash, assigned: null, replaced: null,
    assign(x) { this.assigned = x; }, replace(x) { this.replaced = x; } };
  const fetches = [];
  const body = el();
  const ctx = {
    location: loc, sessionStorage: store(session), localStorage: store(local),
    history: { replaceState(_s, _t, url) { const n = new URL(url, loc.origin); loc.href = n.href; loc.pathname = n.pathname; loc.search = n.search; loc.hash = n.hash; loc.replacedHistory = url; } },
    document: { body, createElement: () => el() },
    fetch: async (url, opts = {}) => { fetches.push([url, opts]); if (String(url).endsWith("/token")) return token(opts); return me(opts); },
    crypto: globalThis.crypto, TextEncoder, URL, URLSearchParams, btoa, console, Promise, Date, JSON, Uint8Array, String, Number,
  };
  ctx.window = ctx;
  ctx.self = ctx;
  ctx.top = framedTop ? {} : ctx;
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  const afterSync = loc.href;
  let h = null;
  if (!href.includes("aimed")) { await ctx.sddAuth.ready; h = await ctx.sddAuth.headers(); } else { await new Promise((r) => setTimeout(r, 50)); }
  await expect({ ctx, loc, fetches, afterSync, h, body });
  console.log("ok", name);
}
const json = (status, b) => ({ status, ok: status < 300, json: async () => b });
const cfg = { sign_in: "required", issuer: "https://auth.x/realms/sdd", client_id: "spinner", site: "https://spinner.x", signup_url: "s", join_url: "j" };
const assert = (c, m) => { if (!c) { throw new Error(m); } };

await run("off does nothing", { href: "https://spinner.x/?edges=a", me: () => json(200, { signIn: { ...cfg, sign_in: "off" }, allowed: true }), expect: ({ h, body }) => { assert(Object.keys(h).length === 0); assert(body.children.length === 0); } });
await run("not signed in shows wall", { href: "https://spinner.x/#data=abc", me: () => json(200, { signIn: cfg, signedIn: false }), expect: ({ h, body }) => { assert(!h.Authorization); assert(body.children.length === 1, "wall"); } });
await run("other host goes to the site", { href: "https://spinner.aimed.org/?edges=z#data=1", me: () => json(200, { signIn: cfg }), expect: ({ loc }) => assert(loc.replaced === "https://spinner.x/?edges=z#data=1", loc.replaced) });
await run("other host carries a GeneTerrain hand-off in the address", {
  href: "https://spinner.aimed.org/",
  local: { spinnerPreload: JSON.stringify({ edgeText: "A\tB\t0.9\nΩ\tC\t0.5", iterations: 40, includeNovel: true }) },
  me: () => json(200, { signIn: cfg }),
  expect: ({ loc }) => {
    const u = new URL(loc.replaced);
    assert(u.origin === "https://spinner.x", loc.replaced);
    const data = new URLSearchParams(u.hash.slice(1)).get("data");
    const obj = JSON.parse(Buffer.from(data, "base64url").toString("utf8"));
    assert(obj.text === "A\tB\t0.9\nΩ\tC\t0.5" && obj.iterations === 40 && obj.includeNovel === true, JSON.stringify(obj));
  },
});
await run("return restores address and exchanges code", {
  href: "https://spinner.x/?code=C1&state=S1&session_state=x&iss=y",
  session: { "spinner-sdd-pending": JSON.stringify({ state: "S1", verifier: "V1", back: "/?edges=https%3A%2F%2Fa#data=Zz", preload: "{\"edgeText\":\"A\"}" }) },
  me: (o) => json(200, { signIn: cfg, signedIn: true, allowed: true, name: "Ada" }),
  token: (o) => { assert(String(o.body).includes("code=C1") && String(o.body).includes("code_verifier=V1") && String(o.body).includes("redirect_uri=https%3A%2F%2Fspinner.x%2F"), "exchange body " + o.body); return json(200, { access_token: "AT", refresh_token: "RT", id_token: "IT", expires_in: 300 }); },
  expect: ({ afterSync, h, ctx, body }) => { assert(afterSync === "https://spinner.x/?edges=https%3A%2F%2Fa#data=Zz", afterSync); assert(h.Authorization === "Bearer AT"); assert(ctx.localStorage.getItem("spinnerPreload")); assert(!ctx.sessionStorage.getItem("spinner-sdd-pending")); assert(body.children.length === 1, "chip"); },
});
await run("stray code with wrong state is stripped, not used", {
  href: "https://spinner.x/?code=C1&state=EVIL&edges=k",
  session: { "spinner-sdd-pending": JSON.stringify({ state: "S1", verifier: "V1", back: "//evil.org/x" }) },
  me: () => json(200, { signIn: cfg, signedIn: false }),
  token: () => { throw new Error("must not exchange"); },
  expect: ({ afterSync, h }) => { assert(afterSync === "https://spinner.x/?edges=k", afterSync); assert(!h.Authorization); },
});
await run("an access token that ran out over a reload goes back through sign-in", {
  href: "https://spinner.x/?edges=r",
  session: { "spinner-sdd-session": JSON.stringify({ access: "OLD", refresh: "RT-from-an-old-version", exp: Date.now() - 1000 }) },
  me: () => json(200, { signIn: cfg, signedIn: false }),
  token: () => { throw new Error("must not use a refresh token from storage"); },
  expect: ({ loc, ctx }) => {
    assert(loc.assigned && loc.assigned.startsWith("https://auth.x/realms/sdd/protocol/openid-connect/auth?"), String(loc.assigned));
    assert(JSON.parse(ctx.sessionStorage.getItem("spinner-sdd-pending")).back === "/?edges=r");
  },
});
{
  let calls = 0;
  await run("the refresh token stays in memory and refreshes there", {
    href: "https://spinner.x/?code=C2&state=S2",
    session: { "spinner-sdd-pending": JSON.stringify({ state: "S2", verifier: "V2", back: "/" }) },
    me: () => json(200, { signIn: cfg, signedIn: true, allowed: true }),
    token: (o) => {
      calls += 1;
      if (calls === 1) return json(200, { access_token: "SHORT", refresh_token: "RT", id_token: "IT", expires_in: 1, refresh_expires_in: 1800 });
      assert(String(o.body).includes("grant_type=refresh_token") && String(o.body).includes("refresh_token=RT"), String(o.body));
      return json(200, { access_token: "NEW", refresh_token: "RT2", expires_in: 300 });
    },
    expect: ({ h, ctx }) => {
      assert(h.Authorization === "Bearer NEW", JSON.stringify(h));
      const stored = ctx.sessionStorage.getItem("spinner-sdd-session");
      assert(!/RT|IT/.test(stored), stored);
    },
  });
}
await run("not allowed shows join wall", {
  href: "https://spinner.x/",
  session: { "spinner-sdd-session": JSON.stringify({ access: "AT", exp: Date.now() + 100000 }) },
  me: (o) => json(200, { signIn: cfg, signedIn: true, allowed: false, code: "join", error: "Join" }),
  expect: ({ body }) => assert(body.children.length === 1 && body.children[0].id === "sddWall", "join wall"),
});
await run("Sign in builds a PKCE request and keeps the address", {
  href: "https://spinner.x/?edges=q#data=1",
  local: { spinnerPreload: "P" },
  me: () => json(200, { signIn: cfg, signedIn: false }),
  expect: async ({ ctx, loc, body }) => {
    const wall = body.children[0];
    const card = wall.children[0];
    const actions = card.children[2];
    const btn = actions.children.find((b) => b.textContent === "Sign in");
    await btn.on();
    const a = new URL(loc.assigned);
    assert(a.origin + a.pathname === "https://auth.x/realms/sdd/protocol/openid-connect/auth", a.href);
    const p = a.searchParams;
    assert(p.get("client_id") === "spinner" && p.get("redirect_uri") === "https://spinner.x/" && p.get("code_challenge_method") === "S256" && p.get("response_type") === "code");
    const pend = JSON.parse(ctx.sessionStorage.getItem("spinner-sdd-pending"));
    assert(pend.state === p.get("state") && pend.back === "/?edges=q#data=1" && pend.preload === "P");
    const crypto = await import("node:crypto");
    const ch = crypto.createHash("sha256").update(pend.verifier).digest("base64url");
    assert(ch === p.get("code_challenge"), "challenge");
  },
});
await run("inside a frame it offers its own tab", {
  href: "https://spinner.x/?edges=q",
  framedTop: true,
  me: () => json(200, { signIn: cfg, signedIn: false }),
  expect: ({ body }) => {
    const actions = body.children[0].children[0].children[2];
    const open = actions.children[0];
    assert(open.textContent === "Open SPINNER" && open.target === "_blank" && open.href === "https://spinner.x/?edges=q", "frame");
  },
});
console.log("all sign-in script checks passed");
