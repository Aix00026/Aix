// aix-bind 部署版（整份粘贴到 Supabase Edge Function aix-bind，关 JWT 验证；含 verify/draw/ota）
// 网页卡（web）与源卡（source）都走本流程绑 UDID，一次生效；
// 绑定成功按类型发 token：web 卡发 web token（开网页），source 卡发 source token（专属源地址）。
// 两种卡不互通：start 时按前缀与库里 key_type 双重核对，回调时核对令牌类型。
// 部署：Supabase 后台新建函数 aix-bind，关 JWT 验证（--no-verify-jwt）。
// 环境自带 SUPABASE_URL / SUPABASE_SECRET_KEYS（新版，旧 SUPABASE_SERVICE_ROLE_KEY 已弃用、仅作回退）；另需自设
// AIX_WEB_URL（网页版地址，回调成功后 301 跳回），不要把密钥写进代码。
//
// 路由（同一函数，query 参数 action 区分）：
//   POST ?action=verify    body {key,udid} → 填设备ID+卡密直验发 token（描述文件只拿一次ID）
//   POST ?action=start     body {key} → 验卡密、发一次性令牌、返回下载地址
//   GET  ?action=profile&token=...   → 返回 .mobileconfig
//   POST ?action=callback&token=...  → 设备回调 plist，绑 UDID，发 source token
//   GET  ?action=show-profile        → 免卡密返回描述文件（只显示本人设备ID）
//   POST ?action=show-callback       → 解析 UDID 跳回网页 ?device_id=...，不存库
//
// 部署前先跑 04-anti-share.sql（frozen_at 列，冻结卡不能绑卡续发 token）。
// 注意：第三方签名软件拉源不带 UDID，绑卡只作发卡门槛；
// 专属源地址（卡密 + source token）由 aix-source endpoint 双验，
// token 到期后重新走一遍本流程复验同一 UDID 才续发。

const SUPABASE_URL = Deno.env.get("SUPABASE_URL")!;
function serviceKey(): string {
  const raw = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (typeof parsed === "string" && parsed) return parsed;
      if (parsed && typeof parsed === "object") {
        const v = (typeof parsed.default === "string" && parsed.default) ? parsed.default : Object.values(parsed).find((x) => typeof x === "string" && x);
        if (typeof v === "string" && v) return v;
      }
    } catch { /* 解析失败走回退 */ }
    if (raw.startsWith("sb_secret_")) return raw;
  }
  return Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") ?? "";
}
const SERVICE_KEY = serviceKey();
const WEB_URL = Deno.env.get("AIX_WEB_URL") ?? "https://aix00026.github.io/Aix/";
const TOKEN_TTL_MS = 10 * 60 * 1000;          // 绑定令牌 10 分钟
const SOURCE_TOKEN_TTL_MS = 30 * 24 * 3600 * 1000; // 专属源地址 30 天
const WEB_TOKEN_TTL_MS = 30 * 24 * 3600 * 1000;    // 网页会话 30 天

const svc = {
  apikey: SERVICE_KEY,
};

async function sha256Hex(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function randomToken(prefix: string): string {
  const bytes = crypto.getRandomValues(new Uint8Array(18));
  const body = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
  return `${prefix}-${body}`;
}

function json(status: number, obj: unknown): Response {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "Access-Control-Allow-Origin": "*",
    },
  });
}

async function rest(path: string, init: RequestInit = {}): Promise<Response> {
  // 只有带 body 时才加 Content-Type：GET 带 application/json 会让 PostgREST 报错
  const headers: Record<string, string> = { ...svc, ...((init.headers as Record<string, string>) ?? {}) };
  if (init.body != null && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  return fetch(`${SUPABASE_URL}/rest/v1/${path}`, { ...init, headers });
}

// ---------- start：验卡密 → 发一次性令牌 ----------
async function handleStart(req: Request, selfUrl: string): Promise<Response> {
  let key = "";
  try {
    key = String((await req.json())?.key ?? "").trim();
  } catch { /* 落到下面统一报错 */ }
  if (!key) return json(401, { error: "missing key" });

  const keyHash = await sha256Hex(key);
  const lookup = await rest(
    `aix_keys?key_hash=eq.${keyHash}&select=id,key_type,enabled,expires_at,bound_udid_hash,frozen_at&limit=1`,
  );
  if (!lookup.ok) return json(500, { error: "lookup failed", upstream_status: lookup.status });
  const rows = await lookup.json();
  if (!rows?.length) return json(401, { error: "invalid key" });
  const row = rows[0];
  // 前缀与库里类型必须一致，防拿错卡/改前缀串用
  const prefixType = key.toUpperCase().startsWith("AIXW-")
    ? "web"
    : key.toUpperCase().startsWith("AIXS-")
    ? "source"
    : "";
  if (!prefixType || prefixType !== row.key_type) {
    return json(403, { error: "wrong_key_type", message: "卡密类型不对" });
  }
  if (!row.enabled) return json(403, { error: "key disabled" });
  if (row.frozen_at) {
    return json(403, { error: "key_frozen", message: "卡密因异常分享已被冻结，联系管理员核查" });
  }
  if (row.expires_at && new Date(row.expires_at).getTime() < Date.now()) {
    return json(403, { error: "key expired" });
  }
  // 已绑定也允许 start：同一设备复验续期；换设备会在 callback 被拒

  const token = randomToken("BIND");
  const ins = await rest("aix_bind_tokens", {
    method: "POST",
    body: JSON.stringify({
      token_hash: await sha256Hex(token),
      key_id: row.id,
      key_type: row.key_type,
      expires_at: new Date(Date.now() + TOKEN_TTL_MS).toISOString(),
    }),
  });
  if (!ins.ok) return json(500, { error: "token create failed" });

  return json(200, {
    profile_url: `${selfUrl}?action=profile&token=${encodeURIComponent(token)}`,
    expires_in_seconds: TOKEN_TTL_MS / 1000,
    key_type: row.key_type,
    already_bound: Boolean(row.bound_udid_hash),
  });
}

// ---------- profile：返回 .mobileconfig ----------
function profileResponse(
  callback: string,
  displayName: string,
  description: string,
  identifier: string,
  filename: string,
): Response {
  const uuid = crypto.randomUUID().toUpperCase();
  const plist = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>PayloadContent</key>
  <dict>
    <key>URL</key>
    <string>${callback.replace(/&/g, "&amp;")}</string>
    <key>DeviceAttributes</key>
    <array>
      <string>UDID</string>
      <string>PRODUCT</string>
      <string>VERSION</string>
    </array>
  </dict>
  <key>PayloadOrganization</key>
  <string>Aix</string>
  <key>PayloadDisplayName</key>
  <string>${displayName}</string>
  <key>PayloadDescription</key>
  <string>${description}</string>
  <key>PayloadIdentifier</key>
  <string>${identifier}</string>
  <key>PayloadType</key>
  <string>Profile Service</string>
  <key>PayloadUUID</key>
  <string>${uuid}</string>
  <key>PayloadVersion</key>
  <integer>1</integer>
</dict>
</plist>`;
  return new Response(plist, {
    headers: {
      "Content-Type": "application/x-apple-aspen-config",
      "Content-Disposition": `attachment; filename="${filename}"`,
      "Cache-Control": "no-store",
    },
  });
}

// ---------- callback：设备 POST plist → 绑 UDID ----------
function handleProfile(selfUrl: string, token: string): Response {
  if (!token) return json(401, { error: "missing token" });
  return profileResponse(
    `${selfUrl}?action=callback&token=${encodeURIComponent(token)}`,
    "Aix 设备绑定",
    "把本机与你的 Aix 卡密绑定。安装后设备会把 UDID、机型和系统版本发送给 Aix 服务器用于绑卡，不安装 VPN、证书或任何限制，完成后不留驻。",
    "io.github.aix00026.aix.bind",
    "aix-bind.mobileconfig",
  );
}

// 免卡密获取设备ID：买卡前先拿到本人 UDID 出示给卖家。不需要卡密、不存库，
// 只能拿到安装描述文件这台设备自己的 UDID。
function handleShowProfile(selfUrl: string): Response {
  return profileResponse(
    `${selfUrl}?action=show-callback`,
    "Aix 获取设备ID",
    "显示本机设备ID（UDID）。安装后设备会把 UDID、机型和系统版本发送给 Aix 服务器并跳回网页显示给你本人，不存库、不安装 VPN、证书或任何限制，完成后不留驻。",
    "io.github.aix00026.aix.show-device-id",
    "aix-device-id.mobileconfig",
  );
}

function extractPlistValue(xml: string, key: string): string | null {
  const re = new RegExp(`<key>${key}</key>\\s*<string>([^<]+)</string>`);
  return xml.match(re)?.[1]?.trim() ?? null;
}

// 回调体是 PKCS#7 签名包裹的 XML plist：按文本读出 plist 段抽字段
async function parseDevice(
  req: Request,
): Promise<{ udid: string; product: string; version: string } | null> {
  const raw = await req.text();
  const start = raw.indexOf("<plist");
  const end = raw.indexOf("</plist>");
  if (start < 0 || end < 0) return null;
  const xml = raw.slice(start, end + "</plist>".length);
  const udid = extractPlistValue(xml, "UDID")?.toUpperCase() ?? "";
  if (!/^[0-9A-F-]{25,40}$/.test(udid)) return null;
  return {
    udid,
    product: extractPlistValue(xml, "PRODUCT") ?? "",
    version: extractPlistValue(xml, "VERSION") ?? "",
  };
}

// 免卡密显示设备ID回调：只跳回网页显示给本人，UDID 不存库
async function handleShowCallback(req: Request): Promise<Response> {
  const device = await parseDevice(req);
  if (!device) return Response.redirect(`${WEB_URL}?device_error=bad_callback`, 301);
  const q = new URLSearchParams({
    device_id: device.udid,
    product: device.product,
    version: device.version,
  });
  return Response.redirect(`${WEB_URL}?${q.toString()}`, 301);
}

async function handleCallback(req: Request, token: string): Promise<Response> {
  if (!token) return json(401, { error: "missing token" });
  const tokenHash = await sha256Hex(token);

  // 令牌校验并原子作废（used_at 为空才更新成功，防重放）
  const claim = await rest(
    `aix_bind_tokens?token_hash=eq.${tokenHash}&used_at=is.null`,
    {
      method: "PATCH",
      headers: { Prefer: "return=representation" },
      body: JSON.stringify({ used_at: new Date().toISOString() }),
    },
  );
  if (!claim.ok) return json(500, { error: "token claim failed" });
  const claimed = await claim.json();
  if (!claimed?.length) return json(401, { error: "invalid or used token" });
  const bind = claimed[0];
  if (new Date(bind.expires_at).getTime() < Date.now()) {
    return json(403, { error: "token expired" });
  }

  // 不验签，靠一次性令牌防伪造；parseDevice 内含 UDID 格式校验
  const device = await parseDevice(req);
  if (!device) return json(400, { error: "bad callback body" });
  const { udid, product, version } = device;
  const udidHash = await sha256Hex(udid);

  // 查卡当前绑定状态
  const lookup = await rest(
    `aix_keys?id=eq.${bind.key_id}&select=key_type,bound_udid_hash,enabled,expires_at,frozen_at&limit=1`,
  );
  if (!lookup.ok) return json(500, { error: "lookup failed", upstream_status: lookup.status });
  const rows = await lookup.json();
  if (!rows?.length) return json(401, { error: "key not found" });
  const row = rows[0];
  if (bind.key_type !== row.key_type) {
    return Response.redirect(`${WEB_URL}?bound=wrong_type`, 301);
  }
  if (!row.enabled) return json(403, { error: "key disabled" });
  if (row.frozen_at) return json(403, { error: "key_frozen" });
  if (row.expires_at && new Date(row.expires_at).getTime() < Date.now()) {
    return json(403, { error: "key expired" });
  }
  if (row.bound_udid_hash && row.bound_udid_hash !== udidHash) {
    // 已绑其他设备：拒绝，跳回网页提示联系管理员解绑
    return Response.redirect(`${WEB_URL}?bound=conflict`, 301);
  }

  // 绑定（或同设备复验）+ 按卡类型轮换 token：
  // source 卡发 source token（专属源地址），web 卡发 web token（网页会话），互不通用
  const isSource = row.key_type === "source";
  const accessToken = randomToken(isSource ? "SRC" : "WEB");
  const patch: Record<string, unknown> = {
    bound_udid_hash: udidHash,
    bound_udid_last4: udid.slice(-4),
    bound_product: product,
    bound_version: version,
    bound_at: new Date().toISOString(),
  };
  if (isSource) {
    patch.source_token_hash = await sha256Hex(accessToken);
    patch.source_token_expires_at =
      new Date(Date.now() + SOURCE_TOKEN_TTL_MS).toISOString();
  } else {
    patch.web_token_hash = await sha256Hex(accessToken);
    patch.web_token_expires_at =
      new Date(Date.now() + WEB_TOKEN_TTL_MS).toISOString();
  }
  const upd = await rest(`aix_keys?id=eq.${bind.key_id}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
  if (!upd.ok) return json(500, { error: "bind failed" });

  // token 明文只经跳回网页的一次性参数传递，网页立即存本地并清地址栏
  // 参数名按类型区分：源卡 st（拼专属源地址），网页卡 wt（存会话）
  // （真机需确认 301 跳回表现；不行则改为返回绑定成功静态页展示地址）
  const param = isSource ? "st" : "wt";
  const q = new URLSearchParams({
    bound: "ok",
    type: row.key_type,
    [param]: accessToken,
    device_id: udid,
    product,
    version,
  });
  return Response.redirect(`${WEB_URL}?${q.toString()}`, 301);
}


// ---------- verify：填设备ID + 卡密直验（描述文件只用于第一次获取设备ID） ----------
// 预绑卡：bound_udid_hash 必须与提交 UDID 哈希一致；未绑卡：首次绑定提交的 UDID。
// 通过后与描述文件绑定成功一样轮换 token：web 发 wt，source 发 st + 专属源地址。
async function handleVerify(req: Request): Promise<Response> {
  let key = "", udid = "";
  try {
    const body = await req.json();
    key = String(body?.key ?? "").trim();
    udid = String(body?.udid ?? body?.device_id ?? "").trim().toUpperCase();
  } catch { /* 落到下面统一报错 */ }
  if (!key) return json(401, { error: "missing_key", message: "先输入卡密" });
  if (!udid) return json(400, { error: "missing_udid", message: "先填设备ID：点上方获取设备ID，装一次描述文件拿到后会自动填好" });
  if (!/^[0-9A-F-]{25,40}$/.test(udid)) {
    return json(400, { error: "bad_udid", message: "设备ID格式不对，重新获取一次再粘贴" });
  }
  const keyHash = await sha256Hex(key);
  const udidHash = await sha256Hex(udid);
  const lookup = await rest(
    `aix_keys?key_hash=eq.${keyHash}&select=id,key_type,enabled,expires_at,bound_udid_hash,frozen_at&limit=1`,
  );
  if (!lookup.ok) return json(500, { error: "lookup failed", upstream_status: lookup.status });
  const rows = await lookup.json();
  if (!rows?.length) return json(401, { error: "invalid_key", message: "卡密无效，检查一下有没有输错" });
  const row = rows[0];
  const prefixType = key.toUpperCase().startsWith("AIXW-") ? "web"
    : key.toUpperCase().startsWith("AIXS-") ? "source" : "";
  if (!prefixType || prefixType !== row.key_type) {
    return json(403, { error: "wrong_key_type", message: "卡密类型不对，网页卡和源卡不互通" });
  }
  if (!row.enabled) return json(403, { error: "key_disabled", message: "卡密已作废，联系管理员" });
  if (row.frozen_at) return json(403, { error: "key_frozen", message: "卡密因异常分享已被冻结，联系管理员核查" });
  if (row.expires_at && new Date(row.expires_at).getTime() < Date.now()) {
    return json(403, { error: "key_expired", message: "卡密已到期，联系管理员续期" });
  }
  if (row.bound_udid_hash && row.bound_udid_hash !== udidHash) {
    return json(403, { error: "device_mismatch", message: "这张卡已绑定其他设备，设备ID对不上；换手机联系管理员解绑" });
  }
  const isSource = row.key_type === "source";
  const accessToken = randomToken(isSource ? "SRC" : "WEB");
  const tokenExpires = new Date(Date.now() + (isSource ? SOURCE_TOKEN_TTL_MS : WEB_TOKEN_TTL_MS)).toISOString();
  const patch: Record<string, unknown> = {
    bound_udid_hash: udidHash,
    bound_udid_last4: udid.slice(-4),
    bound_at: new Date().toISOString(),
  };
  if (isSource) { patch.source_token_hash = await sha256Hex(accessToken); patch.source_token_expires_at = tokenExpires; }
  else { patch.web_token_hash = await sha256Hex(accessToken); patch.web_token_expires_at = tokenExpires; }
  // 原子条件：未绑或已绑同一设备才更新，防并发抢绑
  const cond = row.bound_udid_hash ? `bound_udid_hash=eq.${udidHash}` : "bound_udid_hash=is.null";
  const upd = await rest(`aix_keys?id=eq.${row.id}&${cond}`, {
    method: "PATCH",
    headers: { Prefer: "return=representation" },
    body: JSON.stringify(patch),
  });
  if (!upd.ok) return json(500, { error: "bind failed" });
  const updated = await upd.json();
  if (!updated?.length) {
    return json(403, { error: "device_mismatch", message: "这张卡已绑定其他设备，设备ID对不上；换手机联系管理员解绑" });
  }
  const out: Record<string, unknown> = {
    ok: true, bound: "ok", type: row.key_type, key_type: row.key_type,
    device_id: udid, token: accessToken, token_expires_at: tokenExpires,
    already_bound: Boolean(row.bound_udid_hash),
  };
  if (isSource) {
    out.st = accessToken;
    out.source_url = `${SUPABASE_URL}/functions/v1/aix-source?key=${encodeURIComponent(key)}&st=${encodeURIComponent(accessToken)}`;
  } else {
    out.wt = accessToken;
  }
  return json(200, out);
}

// ---------- draw：圣诞水晶球每日抽奖（服务端判定，按设备防刷） ----------
// POST ?action=draw body {udid}
// 概率：谢谢参与 50% / 源卡1天 35% / 3天 12% / 7天 3%（最高7天）。
// 每设备每天（Asia/Shanghai）一次，aix_draws 唯一约束防并发刷。
// 中奖直接生成源卡绑本机 UDID 并下发专属源地址，不返回完整卡密展示。
async function handleDraw(req: Request): Promise<Response> {
  let udid = "";
  try {
    const body = await req.json();
    udid = String(body?.udid ?? body?.device_id ?? "").trim().toUpperCase();
  } catch { /* 落到下面统一报错 */ }
  if (!udid) return json(400, { error: "missing_udid", message: "先填写本机设备 ID（UDID）再抽奖" });
  if (!/^[0-9A-F-]{25,40}$/.test(udid)) {
    return json(400, { error: "bad_udid", message: "设备ID格式不对，重新获取一次再粘贴" });
  }
  const udidHash = await sha256Hex(udid);
  // Asia/Shanghai 日期
  const drawDate = new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);

  // 先占位插入（prize_days 先 0），唯一冲突 = 今天已抽过
  const ins = await rest("aix_draws", {
    method: "POST",
    headers: { Prefer: "return=representation" },
    body: JSON.stringify({
      udid_hash: udidHash, udid_last4: udid.slice(-4),
      draw_date: drawDate, prize_days: 0,
    }),
  });
  if (!ins.ok) {
    // 已抽过：返回今天结果；中奖的补发专属源（同设备轮换 token）
    const lookup = await rest(
      `aix_draws?udid_hash=eq.${udidHash}&draw_date=eq.${drawDate}&select=prize_days,key_id&limit=1`,
    );
    if (lookup.ok) {
      const rows = await lookup.json();
      if (rows?.length) {
        const row = rows[0];
        if (row.prize_days > 0 && row.key_id) {
          const reissue = await issueDrawSource(row.key_id, udid);
          if (reissue) {
            return json(200, { ok: true, already: true, prize_days: row.prize_days, ...reissue });
          }
        }
        return json(200, { ok: true, already: true, prize_days: row.prize_days ?? 0,
          message: "今天已经抽过了，明天再来" });
      }
    }
    return json(500, { error: "draw failed", message: "抽奖尚未开通，请稍后再来" });
  }
  const drawRow = (await ins.json())?.[0];

  // 服务端随机判定
  const roll = crypto.getRandomValues(new Uint32Array(1))[0] % 100;
  const prizeDays = roll < 50 ? 0 : roll < 85 ? 1 : roll < 97 ? 3 : 7;
  if (prizeDays === 0) {
    return json(200, { ok: true, already: false, prize_days: 0,
      message: "这次没中，明天再来试试手气" });
  }

  // 生成源卡：明文只进 source_url 下发本机，不单独返回展示
  const key = randomToken("AIXS");
  const expiresAt = new Date(Date.now() + prizeDays * 24 * 3600 * 1000).toISOString();
  const accessToken = randomToken("SRC");
  const tokenExpires = new Date(Date.now() + SOURCE_TOKEN_TTL_MS).toISOString();
  const keyIns = await rest("aix_keys", {
    method: "POST",
    headers: { Prefer: "return=representation" },
    body: JSON.stringify({
      key_hash: await sha256Hex(key), key_type: "source",
      note: `圣诞水晶球抽奖${prizeDays}天`, enabled: true,
      expires_at: expiresAt,
      bound_udid_hash: udidHash, bound_udid_last4: udid.slice(-4),
      bound_at: new Date().toISOString(),
      source_token_hash: await sha256Hex(accessToken),
      source_token_expires_at: tokenExpires,
    }),
  });
  if (!keyIns.ok) return json(500, { error: "prize create failed", message: "中奖发卡失败，明天再点一次补发" });
  const keyRow = (await keyIns.json())?.[0];

  await rest(`aix_draws?id=eq.${drawRow.id}`, {
    method: "PATCH",
    body: JSON.stringify({ prize_days: prizeDays, key_id: keyRow.id }),
  });

  return json(200, {
    ok: true, already: false, prize_days: prizeDays,
    expires_at: expiresAt, token_expires_at: tokenExpires,
    source_url: `${SUPABASE_URL}/functions/v1/aix-source?key=${encodeURIComponent(key)}&st=${encodeURIComponent(accessToken)}`,
    message: `恭喜中了 ${prizeDays} 天源卡`,
  });
}

// 已中奖补发：轮换 source token 并重拼专属源地址。
// 注意：卡密明文不落库，补发需要明文拼地址——故抽奖卡明文无法找回，
// 补发改为新建一张同天数源卡绑本机（旧卡作废），保证客户端能恢复。
async function issueDrawSource(oldKeyId: string, udid: string): Promise<Record<string, unknown> | null> {
  const lookup = await rest(
    `aix_keys?id=eq.${oldKeyId}&select=expires_at,enabled&limit=1`,
  );
  if (!lookup.ok) return null;
  const rows = await lookup.json();
  if (!rows?.length || !rows[0].enabled) return null;
  const expiresAt = rows[0].expires_at;
  if (expiresAt && new Date(expiresAt).getTime() < Date.now()) return null;
  const udidHash = await sha256Hex(udid);
  const key = randomToken("AIXS");
  const accessToken = randomToken("SRC");
  const tokenExpires = new Date(Date.now() + SOURCE_TOKEN_TTL_MS).toISOString();
  const keyIns = await rest("aix_keys", {
    method: "POST",
    headers: { Prefer: "return=representation" },
    body: JSON.stringify({
      key_hash: await sha256Hex(key), key_type: "source",
      note: "圣诞水晶球抽奖补发", enabled: true, expires_at: expiresAt,
      bound_udid_hash: udidHash, bound_udid_last4: udid.slice(-4),
      bound_at: new Date().toISOString(),
      source_token_hash: await sha256Hex(accessToken),
      source_token_expires_at: tokenExpires,
    }),
  });
  if (!keyIns.ok) return null;
  const keyRow = (await keyIns.json())?.[0];
  // 作废旧卡并把抽奖记录指向新卡，防一奖多卡并存
  await rest(`aix_keys?id=eq.${oldKeyId}`, {
    method: "PATCH", body: JSON.stringify({ enabled: false }),
  });
  await rest(`aix_draws?key_id=eq.${oldKeyId}`, {
    method: "PATCH", body: JSON.stringify({ key_id: keyRow.id }),
  });
  return {
    expires_at: expiresAt, token_expires_at: tokenExpires,
    source_url: `${SUPABASE_URL}/functions/v1/aix-source?key=${encodeURIComponent(key)}&st=${encodeURIComponent(accessToken)}`,
  };
}

// ---------- OTA：付费证书 HTTPS 安装（绝不配对） ----------
// POST ?action=ota-sign body {bundle_id, app_name, version, file_size}
//   → 建临时记录、发私有桶签名上传地址 + manifest 地址。
// GET  ?action=ota-manifest&id=<uuid> → OTA plist（内含 1 小时签名 IPA 地址）。
// 客户端 itms-services 打开 manifest，系统 HTTPS 下载安装。
// 防滥用：同 IP 每小时最多 10 次、记录 2 小时过期并顺手清过期对象。
// 免费版单文件上限 50MB：新客户端分片上传（每片 32MB，总上限 500MB），
// 下载走 ota-file 流式拼回整包并支持 Range；旧客户端单文件仍限 50MB。
const OTA_BUCKET = "aix-ota";
const OTA_MAX_SIZE = 50 * 1024 * 1024;
const OTA_CHUNK_SIZE = 32 * 1024 * 1024;
const OTA_MAX_CHUNKED_SIZE = 500 * 1024 * 1024;

function otaChunkCount(size: number): number {
  return Math.max(1, Math.ceil(size / OTA_CHUNK_SIZE));
}
function otaPartPath(id: string, index: number): string {
  return `ota/${id}/part-${String(index).padStart(3, "0")}`;
}
// 过期记录的对象顺手删掉，免得免费桶 1GB 被临时包塞满（best effort）
async function cleanupExpiredOta(): Promise<void> {
  try {
    const now = new Date().toISOString();
    const q = await rest(
      `aix_ota_installs?expires_at=lt.${encodeURIComponent(now)}&select=id,object_path,file_size&limit=20`,
    );
    if (!q.ok) return;
    const rows = await q.json();
    if (!Array.isArray(rows) || !rows.length) return;
    const prefixes: string[] = [];
    for (const row of rows) {
      if (String(row.object_path).endsWith("/parts")) {
        for (let i = 0; i < otaChunkCount(Number(row.file_size ?? 0)); i++) {
          prefixes.push(otaPartPath(row.id, i));
        }
      } else {
        prefixes.push(String(row.object_path));
      }
    }
    await fetch(`${SUPABASE_URL}/storage/v1/object/${OTA_BUCKET}`, {
      method: "DELETE",
      headers: { ...svc, "Content-Type": "application/json" },
      body: JSON.stringify({ prefixes }),
    }).catch(() => {});
    for (const row of rows) {
      await rest(`aix_ota_installs?id=eq.${row.id}`, { method: "DELETE" }).catch(() => {});
    }
  } catch { /* 清理失败不挡安装 */ }
}

function xmlEscape(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&apos;");
}

async function handleOtaSign(req: Request, selfUrl: string): Promise<Response> {
  let body: any = {};
  try { body = await req.json(); } catch { /* 落到统一报错 */ }
  const bundleId = String(body?.bundle_id ?? "").trim();
  const appName = String(body?.app_name ?? "").trim().slice(0, 80) || "应用";
  const version = String(body?.version ?? "1.0").trim().slice(0, 32) || "1.0";
  const size = Number(body?.file_size ?? 0);
  if (!/^[A-Za-z0-9][A-Za-z0-9.\-]*$/.test(bundleId)) {
    return json(400, { error: "bad_bundle_id", message: "包名不对，重新签名再试" });
  }
  if (!size || size <= 0) return json(400, { error: "bad_size", message: "安装包大小不对" });
  const chunked = body?.chunked === true;
  const cap = chunked ? OTA_MAX_CHUNKED_SIZE : OTA_MAX_SIZE;
  if (size > cap) {
    return json(413, { error: "too_large", message: `应用超过 ${cap / 1024 / 1024}MB，云端安装传不了` });
  }
  await cleanupExpiredOta();
  const ip = (req.headers.get("x-forwarded-for") ?? "").split(",")[0].trim();
  const ipHash = ip ? await sha256Hex("ota:" + ip) : "";
  if (ipHash) {
    const since = new Date(Date.now() - 3600 * 1000).toISOString();
    const recent = await rest(
      `aix_ota_installs?ip_hash=eq.${ipHash}&created_at=gte.${encodeURIComponent(since)}&select=id`,
    );
    if (recent.ok) {
      const rows = await recent.json();
      if (Array.isArray(rows) && rows.length >= 10) {
        return json(429, { error: "rate_limited", message: "安装太频繁，过一会儿再试" });
      }
    }
  }
  const id = crypto.randomUUID();
  const objectPath = chunked ? `ota/${id}/parts` : `ota/${id}/app.ipa`;
  const ins = await rest("aix_ota_installs", {
    method: "POST",
    body: JSON.stringify({
      id, bundle_id: bundleId, app_name: appName, version,
      file_size: size, object_path: objectPath, ip_hash: ipHash,
      expires_at: new Date(Date.now() + 2 * 3600 * 1000).toISOString(),
    }),
  });
  if (!ins.ok) {
    return json(500, { error: "ota_create_failed", message: "云端安装还没开通或暂时不可用，稍后再试" });
  }
  const partPaths = chunked
    ? Array.from({ length: otaChunkCount(size) }, (_, i) => otaPartPath(id, i))
    : [objectPath];
  const uploadUrls: string[] = [];
  for (const partPath of partPaths) {
    const sign = await fetch(
      `${SUPABASE_URL}/storage/v1/object/upload/sign/${OTA_BUCKET}/${partPath}`,
      { method: "POST", headers: { ...svc, "Content-Type": "application/json" }, body: "{}" },
    );
    const data = sign.ok ? await sign.json() : null;
    const rel = String(data?.url ?? "");
    if (!rel) {
      await rest(`aix_ota_installs?id=eq.${id}`, { method: "DELETE" }).catch(() => {});
      return json(500, { error: "ota_sign_failed", message: "拿云端上传地址失败，稍后再试" });
    }
    uploadUrls.push(`${SUPABASE_URL}/storage/v1${rel}`);
  }
  return json(200, {
    id,
    upload_url: uploadUrls[0],
    upload_urls: uploadUrls,
    chunk_size: OTA_CHUNK_SIZE,
    chunk_count: uploadUrls.length,
    manifest_url: `${selfUrl}?action=ota-manifest&id=${id}`,
  });
}

async function handleOtaManifest(id: string, selfUrl: string): Promise<Response> {
  if (!/^[0-9a-f-]{36}$/i.test(id)) return json(400, { error: "bad_id" });
  const q = await rest(
    `aix_ota_installs?id=eq.${id}&select=bundle_id,app_name,version,object_path,file_size,expires_at&limit=1`,
  );
  const rows = q.ok ? await q.json() : [];
  if (!rows?.length) return json(404, { error: "not_found", message: "安装链接已失效，重新签名安装" });
  const row = rows[0];
  if (row.expires_at && new Date(row.expires_at).getTime() < Date.now()) {
    return json(410, { error: "expired", message: "安装链接已过期，重新签名安装" });
  }
  let ipaUrl: string;
  if (String(row.object_path).endsWith("/parts")) {
    // 分片包：系统从 ota-file 下载，后端流式拼回整包（支持 Range 断点续传）
    ipaUrl = `${selfUrl}?action=ota-file&id=${id}`;
  } else {
    const sign = await fetch(
      `${SUPABASE_URL}/storage/v1/object/sign/${OTA_BUCKET}/${row.object_path}`,
      {
        method: "POST",
        headers: { ...svc, "Content-Type": "application/json" },
        body: JSON.stringify({ expiresIn: 3600 }),
      },
    );
    if (!sign.ok) return json(500, { error: "ota_sign_failed", message: "拿安装包地址失败" });
    const data = await sign.json();
    ipaUrl = `${SUPABASE_URL}/storage/v1${data.signedURL ?? data.signedUrl ?? ""}`;
  }
  const plist = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>items</key>
  <array>
    <dict>
      <key>assets</key>
      <array>
        <dict>
          <key>kind</key><string>software-package</string>
          <key>url</key><string>${xmlEscape(ipaUrl)}</string>
        </dict>
      </array>
      <key>metadata</key>
      <dict>
        <key>bundle-identifier</key><string>${xmlEscape(row.bundle_id)}</string>
        <key>bundle-version</key><string>${xmlEscape(row.version || "1.0")}</string>
        <key>kind</key><string>software</string>
        <key>title</key><string>${xmlEscape(row.app_name || "应用")}</string>
      </dict>
    </dict>
  </array>
</dict>
</plist>`;
  return new Response(plist, {
    status: 200,
    headers: { "Content-Type": "text/xml; charset=utf-8", "Cache-Control": "no-store" },
  });
}

// GET/HEAD ?action=ota-file&id=<uuid> → 分片拼回整包流式下载，支持 Range。
async function handleOtaFile(req: Request, id: string): Promise<Response> {
  if (!/^[0-9a-f-]{36}$/i.test(id)) return json(400, { error: "bad_id" });
  const q = await rest(
    `aix_ota_installs?id=eq.${id}&select=object_path,file_size,expires_at&limit=1`,
  );
  const rows = q.ok ? await q.json() : [];
  if (!rows?.length || !String(rows[0].object_path).endsWith("/parts")) {
    return json(404, { error: "not_found", message: "安装链接已失效，重新签名安装" });
  }
  const row = rows[0];
  if (row.expires_at && new Date(row.expires_at).getTime() < Date.now()) {
    return json(410, { error: "expired", message: "安装链接已过期，重新签名安装" });
  }
  const total = Number(row.file_size ?? 0);
  if (!total) return json(500, { error: "bad_size" });
  let start = 0;
  let end = total - 1;
  const range = req.headers.get("range") ?? "";
  const m = range.match(/^bytes=(\d*)-(\d*)$/);
  if (m && (m[1] || m[2])) {
    if (!m[1]) {
      const suffix = Number(m[2]);
      start = Math.max(0, total - suffix);
    } else {
      start = Number(m[1]);
      end = m[2] ? Math.min(Number(m[2]), total - 1) : total - 1;
    }
    if (start > end || start >= total) {
      return new Response(null, {
        status: 416,
        headers: { "Content-Range": `bytes */${total}`, "Accept-Ranges": "bytes" },
      });
    }
  }
  const length = end - start + 1;
  const headers: Record<string, string> = {
    "Content-Type": "application/octet-stream",
    "Content-Disposition": 'attachment; filename="app.ipa"',
    "Accept-Ranges": "bytes",
    "Content-Length": String(length),
    "Cache-Control": "no-store",
  };
  if (m) headers["Content-Range"] = `bytes ${start}-${end}/${total}`;
  if (req.method === "HEAD") {
    return new Response(null, { status: m ? 206 : 200, headers });
  }
  const stream = new ReadableStream<Uint8Array>({
    async start(controller) {
      try {
        let pos = start;
        while (pos <= end) {
          const index = Math.floor(pos / OTA_CHUNK_SIZE);
          const localStart = pos - index * OTA_CHUNK_SIZE;
          const localEnd = Math.min(end - index * OTA_CHUNK_SIZE, OTA_CHUNK_SIZE - 1);
          const upstream = await fetch(
            `${SUPABASE_URL}/storage/v1/object/${OTA_BUCKET}/${otaPartPath(id, index)}`,
            { headers: { ...svc, Range: `bytes=${localStart}-${localEnd}` } },
          );
          if (!upstream.ok || !upstream.body) {
            controller.error(new Error(`part ${index} ${upstream.status}`));
            return;
          }
          // 上游若忽略 Range 回整片（200），跳过片内偏移、截到所需长度
          let skip = upstream.status === 200 ? localStart : 0;
          let remaining = localEnd - localStart + 1;
          const reader = upstream.body.getReader();
          while (remaining > 0) {
            const { done, value } = await reader.read();
            if (done || !value) break;
            let chunk = value;
            if (skip > 0) {
              if (chunk.length <= skip) { skip -= chunk.length; continue; }
              chunk = chunk.subarray(skip);
              skip = 0;
            }
            if (chunk.length > remaining) chunk = chunk.subarray(0, remaining);
            controller.enqueue(chunk);
            remaining -= chunk.length;
          }
          await reader.cancel().catch(() => {});
          if (remaining > 0) {
            controller.error(new Error(`part ${index} short`));
            return;
          }
          pos = index * OTA_CHUNK_SIZE + localEnd + 1;
        }
        controller.close();
      } catch (e) {
        controller.error(e);
      }
    },
  });
  return new Response(stream, { status: m ? 206 : 200, headers });
}

Deno.serve(async (req: Request) => {
  const url = new URL(req.url);
  // req.url 在 Edge 运行时里是内部地址（http 且缺 /functions/v1），自拼公开地址
  const selfUrl = `${SUPABASE_URL}/functions/v1/aix-bind`;
  const action = url.searchParams.get("action") ?? "";
  const token = url.searchParams.get("token") ?? "";

  if (req.method === "OPTIONS") {
    return new Response(null, {
      headers: {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "content-type",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      },
    });
  }
  if (action === "start" && req.method === "POST") return handleStart(req, selfUrl);
  if (action === "verify" && req.method === "POST") return handleVerify(req);
  if (action === "draw" && req.method === "POST") return handleDraw(req);
  if (action === "ota-sign" && req.method === "POST") return handleOtaSign(req, selfUrl);
  if (action === "ota-manifest" && req.method === "GET") return handleOtaManifest(url.searchParams.get("id") ?? "", selfUrl);
  if (action === "ota-file" && (req.method === "GET" || req.method === "HEAD")) return handleOtaFile(req, url.searchParams.get("id") ?? "");
  if (action === "profile" && req.method === "GET") return handleProfile(selfUrl, token);
  if (action === "callback" && req.method === "POST") return handleCallback(req, token);
  if (action === "show-profile" && req.method === "GET") return handleShowProfile(selfUrl);
  if (action === "show-callback" && req.method === "POST") return handleShowCallback(req);
  return json(404, { error: "unknown action" });
});
