// Tests for the SDD site limits and the bot rule (middleware.js).
// Run: node --test tests/   (tests/test_site_limits_js.py runs this from pytest when node is there)
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  agentKind,
  botRule,
  createSiteLimiter,
  FREE_PER_HOUR,
  HOUR_MS,
  PAGE_COST,
  parseSyncAnswer,
  requestCost,
  robotsTxt,
  syncSiteLimits,
  tooManyRequests,
  visitorKey,
  hasDeveloperKey,
  isLimitedHost,
  hostOf,
} from "../middleware.js";
import middleware from "../middleware.js";

const H = (o = {}) => new Headers(o);
const CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
const T0 = Date.UTC(2026, 11, 21, 10, 0, 0); // a Monday, 10:00 UTC
const KEY = "v:" + "a".repeat(64);

test("user agents: people, crawlers, scripts and previews", () => {
  assert.equal(agentKind(CHROME), "person");
  assert.equal(agentKind("curl/8.4.0"), "script");
  assert.equal(agentKind("python-requests/2.32"), "script");
  assert.equal(agentKind(""), "script");
  assert.equal(agentKind("Mozilla/5.0 (compatible; Googlebot/2.1)"), "search");
  assert.equal(agentKind("Mozilla/5.0 AppleWebKit/537.36 (compatible; GPTBot/1.2)"), "ai");
  assert.equal(agentKind("Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)"), "preview");
  assert.equal(agentKind("Mozilla/5.0 HeadlessChrome/120.0"), "script");
});

test("bot rule: 403 outside the home page, robots.txt and icons; previews and signed-in people served", () => {
  assert.deepEqual(botRule({ path: "/api/analyze", userAgent: "curl/8" }), { serve: false, status: 403 });
  assert.equal(botRule({ path: "/", userAgent: "curl/8" }).serve, true);
  assert.equal(botRule({ path: "/robots.txt", userAgent: "GPTBot" }).serve, true);
  assert.equal(botRule({ path: "/favicon.ico", userAgent: "GPTBot" }).serve, true);
  assert.equal(botRule({ path: "/api/analyze", userAgent: "curl/8", signedIn: true }).serve, true);
  assert.deepEqual(botRule({ path: "/index.html", userAgent: "LinkedInBot/1.0 (compatible; Mozilla/5.0)" }), { serve: true, preview: "linkedinbot" });
  assert.deepEqual(botRule({ path: "/x", userAgent: CHROME }), { serve: true });
});

test("cost: a page or an action is 4 quarters, a background fetch or prefetch 1, a preflight 0", () => {
  assert.equal(requestCost("GET", H({ "sec-fetch-dest": "document" })), PAGE_COST);
  assert.equal(requestCost("POST", H({ "sec-fetch-dest": "empty" })), PAGE_COST);
  assert.equal(requestCost("GET", H({ "sec-fetch-dest": "empty" })), 1);
  assert.equal(requestCost("GET", H({ "sec-purpose": "prefetch" })), 1);
  assert.equal(requestCost("OPTIONS", H()), 0);
});

test("free cap: 100 pages an hour; a refused request adds nothing; the next hour starts again", () => {
  const l = createSiteLimiter();
  for (let i = 0; i < FREE_PER_HOUR; i++) assert.equal(l.decide(KEY, PAGE_COST, T0).allow, true);
  const no = l.decide(KEY, PAGE_COST, T0);
  assert.equal(no.allow, false);
  assert.equal(no.window, "hour");
  assert.equal(l.decide(KEY, 1, T0).allow, false);
  assert.equal(l.peek(KEY).pending, FREE_PER_HOUR * PAGE_COST);
  assert.equal(l.decide(KEY, PAGE_COST, T0 + HOUR_MS).allow, true);
});

test("background fetches cost a quarter: 400 of them an hour", () => {
  const l = createSiteLimiter();
  for (let i = 0; i < 400; i++) assert.equal(l.decide(KEY, 1, T0).allow, true);
  assert.equal(l.decide(KEY, 1, T0).allow, false);
});

test("sync: sends pending quarters, takes Console's total and limit, then counts against them", () => {
  const l = createSiteLimiter();
  l.decide(KEY, PAGE_COST, T0);
  assert.equal(l.shouldSync(T0), true); // a key Console hasn't seen
  const hits = l.takeBatch(T0);
  assert.deepEqual(hits, [{ key: KEY, n: 4 }]);
  assert.equal(l.shouldSync(T0), false); // one in flight
  l.applyAnswer(hits, parseSyncAnswer({ hour: new Date(T0).toISOString(), entries: [{ key: KEY, used: 396, limit: 400, level: "visitor" }] }), T0);
  assert.equal(l.peek(KEY).used, 396);
  assert.equal(l.peek(KEY).inflight, 0);
  assert.equal(l.decide(KEY, PAGE_COST, T0).allow, true);
  assert.equal(l.decide(KEY, 1, T0).allow, false);
});

test("sync failure: the counts stay here and the last limits hold", () => {
  const l = createSiteLimiter();
  l.decide(KEY, PAGE_COST, T0);
  const hits = l.takeBatch(T0);
  l.failBatch(hits, T0);
  assert.equal(l.peek(KEY).pending, 4);
  assert.equal(l.peek(KEY).limit, FREE_PER_HOUR * PAGE_COST);
});

test("a member's level: Console's limit, or none for the owner", () => {
  const l = createSiteLimiter();
  const a = "a:3f1c2d4e-0000-4000-8000-000000000001";
  l.decide(a, PAGE_COST, T0);
  const hits = l.takeBatch(T0);
  l.applyAnswer(hits, parseSyncAnswer({ hour: new Date(T0).toISOString(), entries: [{ key: a, used: 4, limit: null, level: "owner" }] }), T0);
  for (let i = 0; i < 1000; i++) assert.equal(l.decide(a, PAGE_COST, T0).allow, true);
});

test("day window: a key held by today's cap stays held across the hour, named and timed by the window", () => {
  const l = createSiteLimiter();
  l.decide(KEY, PAGE_COST, T0);
  const hits = l.takeBatch(T0);
  const dayEnd = Date.UTC(2026, 11, 22);
  l.applyAnswer(
    hits,
    parseSyncAnswer({
      hour: new Date(T0).toISOString(),
      entries: [
        {
          key: KEY,
          used: 4,
          limit: 4,
          level: "visitor",
          window: "day",
          resets_at: new Date(dayEnd).toISOString(),
          windows: { hour: { used: 4, limit: 400 }, day: { used: 800, limit: 800 }, week: { used: 800, limit: 2000 }, month: { used: 800, limit: 8000 } },
        },
      ],
    }),
    T0,
  );
  const no = l.decide(KEY, PAGE_COST, T0);
  assert.equal(no.allow, false);
  assert.equal(no.window, "day");
  assert.equal(no.cap, 800);
  // The next hour: still held (nothing left today), and asked about at the next sync.
  const later = T0 + HOUR_MS + 1000;
  const still = l.decide(KEY, PAGE_COST, later);
  assert.equal(still.allow, false);
  assert.equal(still.window, "day");
  assert.equal(l.shouldSync(later), true);
  assert.deepEqual(l.takeBatch(later), [{ key: KEY, n: 0 }]);
  const r = tooManyRequests({ page: true, window: still.window, cap: still.cap, resetsAt: still.resetsAt, now: later });
  assert.equal(r.status, 429);
  assert.equal(Number(r.headers.get("retry-after")), Math.ceil((dayEnd - later) / 1000));
  // After the day resets, a fresh hour.
  assert.equal(l.decide(KEY, PAGE_COST, dayEnd + 1000).allow, true);
});

test("refusals: the page names the window; JSON for API calls", async () => {
  const page = tooManyRequests({ page: true, window: "week", cap: 2000, resetsAt: T0 + 3600_000 * 30, now: T0 });
  const html = await page.text();
  assert.match(html, /Too many requests this week/);
  assert.match(html, /\(500\)/);
  assert.equal(page.headers.get("cache-control"), "no-store");
  const api = tooManyRequests({ page: false, now: T0 + 60_000, extraHeaders: { "access-control-allow-origin": "*" } });
  assert.equal(api.headers.get("retry-after"), "3540");
  assert.equal(api.headers.get("access-control-allow-origin"), "*");
  assert.deepEqual(await api.json(), { error: "rate_limited", window: "hour", retry_after: 3540, message: "Too many requests this hour." });
});

test("parseSyncAnswer skips a limit that is not a number or null", () => {
  const a = parseSyncAnswer({ entries: [{ key: "v:x", used: 1, limit: "lots" }, { key: "v:y", used: 1, limit: null }] });
  assert.deepEqual(a.entries.map((e) => e.key), ["v:y"]);
  assert.equal(parseSyncAnswer({ nope: 1 }), null);
});

test("robots.txt: previews allowed, everyone else only the home page", () => {
  const txt = robotsTxt("SPINNER");
  assert.match(txt, /User-agent: Slackbot\n/);
  assert.match(txt, /User-agent: \*\nAllow: \/\$\nDisallow: \/\n/);
});

test("visitor keys are an HMAC of the address, 64 hex", async () => {
  const k = await visitorKey("203.0.113.9", "s");
  assert.match(k, /^v:[0-9a-f]{64}$/);
  assert.notEqual(k, await visitorKey("203.0.113.9", "t"));
});

test("syncSiteLimits: unconfigured stays local; configured posts the hits with the app slug", async () => {
  const logs = [];
  const log = { once: (m) => logs.push(m), say: (m) => logs.push(m) };
  const l = createSiteLimiter();
  l.decide(KEY, PAGE_COST, T0);
  assert.equal(await syncSiteLimits(l, { app: "spinner", consoleUrl: "https://c.example", token: async () => null, log }, T0), "unconfigured");
  assert.equal(l.peek(KEY).pending, 4);
  assert.equal(logs.length, 1);
  let sent;
  const fetch = async (url, init) => {
    sent = { url, init };
    return new Response(JSON.stringify({ hour: new Date(T0).toISOString(), free_per_hour: 100, entries: [{ key: KEY, used: 8, limit: 400, level: "visitor" }] }), { status: 200 });
  };
  assert.equal(await syncSiteLimits(l, { app: "spinner", consoleUrl: "https://c.example", token: async () => "tok", fetch, log }, T0 + 6000), "ok");
  assert.equal(sent.url, "https://c.example/api/v1/limits/sync");
  assert.equal(sent.init.headers.authorization, "Bearer tok");
  assert.deepEqual(JSON.parse(sent.init.body), { app: "spinner", hits: [{ key: KEY, n: 4 }] });
  assert.equal(l.peek(KEY).used, 8);
  assert.equal(l.peek(KEY).pending, 0);
});

test("developer keys: listed and unexpired keys pass, as api/analyze.py reads them", () => {
  const env = { SPINNER_API_KEYS: "spnr_a:owner, spnr_b:lab:2020-01-01", SPINNER_API_KEYS_SDD_TARGETS: "spnr_c:targets:2099-01-01", SPINNER_API_KEYSX: "spnr_e" };
  assert.equal(hasDeveloperKey(H({ "x-api-key": "spnr_a" }), env), true);
  assert.equal(hasDeveloperKey(H({ authorization: "Bearer spnr_c" }), env), true);
  assert.equal(hasDeveloperKey(H({ "x-api-key": "spnr_b" }), env), false);
  assert.equal(hasDeveloperKey(H({ "x-api-key": "spnr_e" }), env), false);
  assert.equal(hasDeveloperKey(H(), env), false);
});

// Requests to an SDD host, where the limits and bot rule apply.
const SDD = "https://spinner.smartdrugdiscovery.org";
const req = (path, headers = {}, method = "GET") => new Request(`${SDD}${path}`, { method, headers: { "x-real-ip": "198.51.100.7", ...headers } });
// Requests to the open academic host, which must always pass through untouched.
const openReq = (path, headers = {}, method = "GET") => new Request(`https://spinner.aimed-lab.org${path}`, { method, headers: { "x-real-ip": "198.51.100.7", ...headers } });

test("host scope: only SDD hosts are limited; the academic host and others are not", () => {
  assert.equal(isLimitedHost("spinner.smartdrugdiscovery.org"), true);
  assert.equal(isLimitedHost("spinner.smartdrugdiscovery.org:443"), true);
  assert.equal(isLimitedHost("SPINNER.SmartDrugDiscovery.org"), true);
  assert.equal(isLimitedHost("spinner.aimed-lab.org"), false);
  assert.equal(isLimitedHost("spinner-tau-seven.vercel.app"), false);
  assert.equal(isLimitedHost(""), false);
  // SDD_LIMITED_HOSTS overrides the default set.
  assert.equal(isLimitedHost("staging.example.org", { SDD_LIMITED_HOSTS: "staging.example.org, other.example" }), true);
  assert.equal(isLimitedHost("spinner.smartdrugdiscovery.org", { SDD_LIMITED_HOSTS: "staging.example.org" }), false);
  // hostOf prefers the Host header, falls back to the URL host.
  assert.equal(hostOf(new Request("https://x.example/a"), new URL("https://x.example/a")), "x.example");
});

test("middleware: the academic host is never limited (open, no 403, no cap)", async () => {
  // A script that would be 403'd on an SDD host is served on the academic host.
  assert.equal((await middleware(openReq("/api/analyze", { "user-agent": "python-requests/2.32" }, "POST"))).headers.get("x-middleware-next"), "1");
  // And it is never capped: well past the free hourly cap, still served.
  const h = { "user-agent": CHROME, "x-real-ip": "203.0.113.200", "sec-fetch-dest": "empty" };
  for (let i = 0; i < FREE_PER_HOUR + 25; i++) {
    assert.equal((await middleware(openReq("/api/analyze", h, "POST"))).headers.get("x-middleware-next"), "1", `academic request ${i + 1}`);
  }
});

test("middleware: robots.txt is host-scoped (SDD gets the restrictive one, academic passes through)", async () => {
  const sdd = await middleware(req("/robots.txt", { "user-agent": "GPTBot" }));
  assert.equal(sdd.status, 200);
  assert.match(await sdd.text(), /Allow: \/\$\nDisallow: \//);
  // The academic host does not serve a robots.txt here; its own allow-all default stands.
  assert.equal((await middleware(openReq("/robots.txt", { "user-agent": "GPTBot" }))).headers.get("x-middleware-next"), "1");
});

test("middleware: scripts get 403 on the API, a person goes on, a preview goes on", async () => {
  const r = await middleware(req("/api/analyze", { "user-agent": "python-requests/2.32" }, "POST"));
  assert.equal(r.status, 403);
  assert.equal(r.headers.get("access-control-allow-origin"), "*");
  assert.equal((await middleware(req("/", { "user-agent": "curl/8" }))).headers.get("x-middleware-next"), "1");
  assert.equal((await middleware(req("/", { "user-agent": CHROME }))).headers.get("x-middleware-next"), "1");
  assert.equal((await middleware(req("/?edges=x", { "user-agent": "Twitterbot/1.0" }))).headers.get("x-middleware-next"), "1");
  assert.equal((await middleware(req("/api/analyze", { "user-agent": CHROME }, "OPTIONS"))).headers.get("x-middleware-next"), "1");
});

test("middleware: local runs are not checked; SDD_SITE_LIMITS=off turns it off", async () => {
  const local = new Request(`${SDD}/api/analyze`, { method: "POST", headers: { "user-agent": "curl/8" } });
  assert.equal((await middleware(local)).headers.get("x-middleware-next"), "1");
  process.env.SDD_SITE_LIMITS = "off";
  try {
    assert.equal((await middleware(req("/api/analyze", { "user-agent": "curl/8" }, "POST"))).headers.get("x-middleware-next"), "1");
  } finally {
    delete process.env.SDD_SITE_LIMITS;
  }
});

test("middleware: a developer key skips the bot rule and the count", async () => {
  process.env.SPINNER_API_KEYS_TEST = "spnr_test:test";
  try {
    const r = await middleware(req("/api/analyze", { "user-agent": "python-requests/2.32", "x-api-key": "spnr_test" }, "POST"));
    assert.equal(r.headers.get("x-middleware-next"), "1");
  } finally {
    delete process.env.SPINNER_API_KEYS_TEST;
  }
});

test("middleware: the 101st analysis in an hour from one address gets a 429 JSON with CORS", async () => {
  const h = { "user-agent": CHROME, "x-real-ip": "192.0.2.55", "sec-fetch-dest": "empty" };
  for (let i = 0; i < FREE_PER_HOUR; i++) {
    const ok = await middleware(req("/api/analyze", h, "POST"));
    assert.equal(ok.headers.get("x-middleware-next"), "1", `request ${i + 1}`);
  }
  const no = await middleware(req("/api/analyze", h, "POST"));
  assert.equal(no.status, 429);
  assert.equal(no.headers.get("access-control-allow-origin"), "*");
  assert.equal((await no.json()).error, "rate_limited");
  const page = await middleware(req("/", { "user-agent": CHROME, "x-real-ip": "192.0.2.55", accept: "text/html" }));
  assert.equal(page.status, 429);
  assert.match(await page.text(), /Too many requests this hour/);
});
