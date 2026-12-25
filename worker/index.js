const ALLOWED = [
  { host: "59-30-12-195.sslip.io", protocol: "http:", prefix: "/live/_definst_/", port: "1935" },
  { host: "konjiam.live.cdn.cloudn.co.kr", protocol: "http:", prefix: "/konjiam/", port: "" },
  { host: "118.46.149.144", protocol: "http:", prefix: "/ramdisk/", port: "8080" },
  { host: "muju.cache.cdn.cloudn.co.kr", protocol: "http:", prefix: "/mujuresort/", port: "" },
  { host: "cctvsec.ktict.co.kr", protocol: "http:", prefix: "/", port: "" },
  // ITS CCTV signed HLS paths use changing numeric camera IDs; keep the host locked and allow HTTPS paths on that host.
  { host: "cctvsec.ktict.co.kr", protocol: "https:", prefix: "/", port: "" },
  { host: "cctvsec.ktict.co.kr", protocol: "https:", prefix: "/71588/", port: "" },
  { host: "cctvsec.ktict.co.kr", protocol: "https:", prefix: "/mstrm0502hls/", port: "8082" },
  { host: "cctvsec.ktict.co.kr", protocol: "https:", prefix: "/mstrm0701hls/", port: "8082" },
  { host: "cctvsec.ktict.co.kr", protocol: "http:", prefix: "/mstrm0502hls/", port: "8081" },
  { host: "cctvsec.ktict.co.kr", protocol: "http:", prefix: "/mstrm0201hls/", port: "8081" },
  { host: "cctvsec.ktict.co.kr", protocol: "http:", prefix: "/mstrm0301hls/", port: "8081" },
  // ITS signed HLS endpoints can return a manifest URL as plain text.
  { host: "cctvsec.ktict.co.kr", protocol: "http:", prefix: "/mstrm0601hls/", port: "8081" }
];

const CORS = {
  "Access-Control-Allow-Origin": "https://endy7977-afk.github.io",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Range, Content-Type",
  "Access-Control-Expose-Headers": "Content-Length, Content-Range, Accept-Ranges, X-Outdoor-Camera-Cache, X-Outdoor-Camera-Upstream-Status, X-Outdoor-Camera-Upstream-Host, X-Outdoor-Camera-Upstream-Content-Type",
  "Vary": "Origin"
};



function decodeXmlText(value) {
  return value
    .split("&lt;").join("<")
    .split("&gt;").join(">")
    .split("&quot;").join('"')
    .split("&apos;").join("'")
    .split("&amp;").join("&")
    .trim();
}

function parseItsXml(xml) {
  function readTag(source, tag) {
    const open = "<" + tag + ">";
    const close = "</" + tag + ">";
    const begin = source.indexOf(open);
    if (begin < 0) return "";
    const valueStart = begin + open.length;
    const valueEnd = source.indexOf(close, valueStart);
    if (valueEnd < 0) return "";
    return decodeXmlText(source.slice(valueStart, valueEnd));
  }

  const rows = xml.split("<data>").slice(1).map(block => {
    const rowXml = block.split("</data>")[0];
    const row = {};
    for (const tag of ["roadsectionid", "filecreatetime", "cctvtype", "cctvurl", "cctvresolution", "coordy", "cctvformat", "cctvname", "coordx"]) {
      row[tag] = readTag(rowXml, tag);
    }
    return row;
  });

  const resultCode = readTag(xml, "resultCode");
  const resultMsg = readTag(xml, "resultMsg");
  if (resultCode || resultMsg) {
    return { header: { resultCode, resultMsg }, body: { data: rows } };
  }
  return {
    coordtype: readTag(xml, "coordtype"),
    datacount: Number(readTag(xml, "datacount") || rows.length),
    data: rows
  };
}
const ITS_CCTV_API = "https://openapi.its.go.kr:9443/cctvInfo";

function validBounds(params) {
  const values = ["minX", "maxX", "minY", "maxY"].map(k => Number(params.get(k)));
  if (values.some(v => !Number.isFinite(v))) return null;
  const [minX, maxX, minY, maxY] = values;
  if (minX < 124 || maxX > 132 || minY < 33 || maxY > 39.5 ||
      minX >= maxX || minY >= maxY || maxX - minX > 2 || maxY - minY > 2) return null;
  return { minX, maxX, minY, maxY };
}

async function getItsCctv(request, env) {
  if (!env.ITS_CCTV_API_KEY) {
    return new Response(JSON.stringify({ error: "ITS_CCTV_API_KEY secret is not configured" }), {
      status: 503, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
    });
  }
  const incoming = new URL(request.url);
  const bounds = validBounds(incoming.searchParams);
  if (!bounds) {
    return new Response(JSON.stringify({
      error: "Provide a valid bounding box: minX, maxX, minY, maxY",
      example: "/cctv?minX=127.0&maxX=127.2&minY=37.3&maxY=37.5&type=all"
    }), { status: 400, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
  }
  const type = incoming.searchParams.get("type") || "all";
  if (!["ex", "its"].includes(type)) {
    return new Response(JSON.stringify({ error: "type must be ex (expressway) or its (national road)" }), {
      status: 400, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
    });
  }
  const query = new URLSearchParams({
    type,
    cctvType: "1",
    minX: String(bounds.minX),
    maxX: String(bounds.maxX),
    minY: String(bounds.minY),
    maxY: String(bounds.maxY),
    getType: "json"
  });
  const cacheKey = new Request(new URL("/__its_cctv_cache?" + query.toString(), request.url).toString(), { method: "GET" });
  const cache = caches.default;
  const cached = await cache.match(cacheKey);
  if (cached) return new Response(cached.body, { status: cached.status, headers: cached.headers });

  const upstreamUrl = new URL(ITS_CCTV_API);
  upstreamUrl.search = new URLSearchParams({ apiKey: env.ITS_CCTV_API_KEY, ...Object.fromEntries(query) }).toString();
  const startedAt = Date.now();
  let upstream;
  try {
    upstream = await fetch(upstreamUrl.toString(), {
      headers: { "Accept": "application/json", "User-Agent": "OutdoorCamera/1.0" },
      signal: AbortSignal.timeout(25000)
    });
  } catch (error) {
    return new Response(JSON.stringify({
      error: "ITS CCTV upstream connection failed",
      endpoint: upstreamUrl.origin + upstreamUrl.pathname,
      failureName: error && error.name ? error.name : "UnknownError",
      elapsedMs: Date.now() - startedAt
    }), {
      status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
    });
  }
  const body = await upstream.text();
  let data;
  try {
    data = JSON.parse(body);
  } catch {
    // The ITS CCTV endpoint can return XML even when getType=json is requested.
    // Normalize successful XML responses so the existing discovery scripts receive JSON.
    if (/^\\s*<response[\\s>]/i.test(body)) {
      data = parseItsXml(body);
    } else {
      return new Response(JSON.stringify({
        error: "ITS CCTV returned an unrecognized response format",
        endpoint: upstreamUrl.origin + upstreamUrl.pathname,
        upstreamStatus: upstream.status,
        upstreamStatusText: upstream.statusText,
        upstreamContentType: upstream.headers.get("Content-Type"),
        upstreamServer: upstream.headers.get("Server"),
        upstreamCfRay: upstream.headers.get("CF-Ray"),
        elapsedMs: Date.now() - startedAt,
        responsePreview: body.slice(0, 300)
      }), { status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
    }
  }
  const result = new Response(JSON.stringify(data), {
    status: upstream.ok ? 200 : upstream.status,
    headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "public, max-age=300" }
  });
  if (upstream.ok) await cache.put(cacheKey, result.clone());
  return result;
}

function allowedTarget(raw) {
  let url;
  try { url = new URL(raw); } catch { return null; }
  const rule = ALLOWED.find(item =>
    url.hostname === item.host &&
    url.protocol === item.protocol &&
    url.port === item.port &&
    url.pathname.startsWith(item.prefix)
  );
  if (!rule || url.username || url.password) return null;
  return url;
}

async function resolveMujuTarget(cam) {
  if (!/^(?:0[1-9]|1[01])$/.test(cam)) return null;
  const pageUrl = "https://m.mdysresort.com/webcam/webcam_via.asp?cam_num=" + cam;
  let response;
  try {
    response = await fetch(pageUrl, {
      method: "GET",
      headers: {
        "User-Agent": "Mozilla/5.0 OutdoorCameraStreamProxy",
        "Referer": "https://m.mdysresort.com/webcam/webcam_20151124.asp"
      },
      redirect: "manual"
    });
  } catch {
    return null;
  }
  if (response.status < 300 || response.status >= 400) return null;
  const location = response.headers.get("Location");
  if (!location) return null;
  const target = allowedTarget(new URL(location, pageUrl).toString());
  if (!target || !/^\/mujuresort\/_definst_\/cam(?:0[1-9]|1[01])\.stream\/playlist\.m3u8$/i.test(target.pathname)) return null;
  if (!target.pathname.includes("/cam" + cam + ".stream/")) return null;
  return target;
}

function proxiedUrl(target) {
  return "/?url=" + encodeURIComponent(target.toString());
}

function rewritePlaylist(text, baseUrl) {
  const lines = text.split(/\r?\n/).map(line => {
    const trimmed = line.trim();
    if (!trimmed) return line;

    if (trimmed.startsWith("#")) {
      return line.replace(/URI="([^"]+)"/g, (_, uri) => {
        const absolute = new URL(uri, baseUrl).toString();
        return 'URI="' + proxiedUrl(absolute) + '"';
      });
    }

    const absolute = new URL(trimmed, baseUrl).toString();
    return proxiedUrl(absolute);
  });
  return lines.join("\n");
}

const O2_CAMERA_CHANNELS = [0, 1, 2, 3, 20, 21, 22, 23];

// Closed diagnostic endpoint: callers can select only one of the eight known O2 channels.
// It reports upstream reachability without exposing an unrestricted proxy.
async function diagnoseO2(request) {
  const incoming = new URL(request.url);
  const camText = incoming.searchParams.get("cam") || "0";
  if (!/^[0-7]$/.test(camText)) {
    return new Response(JSON.stringify({ error: "cam must be an integer from 0 to 7" }), {
      status: 400, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }
    });
  }
  const channel = O2_CAMERA_CHANNELS[Number(camText)];
  const sourceUrl = "http://118.46.149.144:8080/ramdisk/cam" + channel + ".m3u8";
  const startedAt = Date.now();
  try {
    const upstream = await fetch(sourceUrl, {
      method: "GET",
      headers: {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Accept": "application/vnd.apple.mpegurl, application/x-mpegURL, */*",
        "Referer": "http://www.o2resort.com/"
      },
      redirect: "manual",
      signal: AbortSignal.timeout(12000)
    });
    const body = await upstream.text();
    const lines = body.split(/\\r?\\n/).map(x => x.trim()).filter(Boolean);
    const childUrls = lines.filter(x => x && !x.startsWith("#")).slice(0, 5).map(x => {
      try { return new URL(x, sourceUrl).toString(); } catch { return x; }
    });
    return new Response(JSON.stringify({
      cam: Number(camText),
      channel,
      sourceUrl,
      upstreamStatus: upstream.status,
      upstreamStatusText: upstream.statusText,
      contentType: upstream.headers.get("Content-Type"),
      finalUrl: upstream.url || sourceUrl,
      isHlsManifest: /^#EXTM3U/m.test(body),
      manifestLines: lines.length,
      childUrlCount: childUrls.length,
      childUrls,
      responsePreview: body.slice(0, 700),
      elapsedMs: Date.now() - startedAt
    }, null, 2), {
      status: 200,
      headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }
    });
  } catch (error) {
    return new Response(JSON.stringify({
      cam: Number(camText),
      channel,
      sourceUrl,
      error: "O2 upstream request failed",
      failureName: error && error.name ? error.name : "UnknownError",
      failureMessage: error && error.message ? error.message.slice(0, 240) : "",
      elapsedMs: Date.now() - startedAt
    }, null, 2), {
      status: 502,
      headers: { ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" }
    });
  }
}

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin");
    if (origin && origin !== "https://endy7977-afk.github.io") {
      return new Response("Origin not allowed", { status: 403 });
    }
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS });
    }
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method not allowed", { status: 405, headers: CORS });
    }

    const incoming = new URL(request.url);
    if (incoming.pathname === "/cctv") return getItsCctv(request, env);
    if (incoming.pathname === "/o2-check") return diagnoseO2(request);
    const mujuCam = incoming.searchParams.get("muju");
    const target = mujuCam ? await resolveMujuTarget(mujuCam) : allowedTarget(incoming.searchParams.get("url") || "");
    if (!target) return new Response(mujuCam ? "Muju stream redirect unavailable" : "Target not allowed", { status: 403, headers: CORS });

    // Cache successful HLS manifests and media segments at the Worker edge.
    // Never cache Range requests or upstream errors such as 401/403.
    const cacheableRequest = request.method === "GET" && !request.headers.has("Range");
    const cacheKey = new Request(incoming.toString(), { method: "GET" });
    let streamCache = null;
    try {
      if (typeof caches !== "undefined") streamCache = caches.default;
    } catch (cacheInitError) {
      console.warn("Stream cache unavailable; bypassing cache:", cacheInitError);
    }
    if (cacheableRequest && streamCache) {
      try {
        const cached = await streamCache.match(cacheKey);
        if (cached) {
          const hitHeaders = new Headers(cached.headers);
          hitHeaders.set("X-Outdoor-Camera-Cache", "HIT");
          return new Response(cached.body, { status: cached.status, headers: hitHeaders });
        }
      } catch (cacheError) {
        // Cache API availability can vary by Worker deployment environment; playback must continue.
        console.warn("Stream cache lookup failed; bypassing cache:", cacheError);
      }
    }

    let upstream;
    let finalTarget = target;
    const redirectTrace = [];
    const headers = new Headers();
    const range = request.headers.get("Range");
    if (range) headers.set("Range", range);
    headers.set("User-Agent", "Mozilla/5.0 OutdoorCameraStreamProxy");
    headers.set("Accept", "application/vnd.apple.mpegurl, application/x-mpegURL, video/*, audio/*, */*");
    // Apply ITS-specific origin headers only to ITS CCTV; leave ski/resort streams unchanged.
    if (finalTarget.hostname === "cctvsec.ktict.co.kr") {
      headers.set("Referer", "https://www.its.go.kr/map/cctv");
      headers.set("Origin", "https://www.its.go.kr");
    }

    try {
      for (let hop = 0; hop <= 3; hop++) {
        upstream = await fetch(finalTarget.toString(), {
          method: request.method,
          headers,
          redirect: "manual"
        });
        if (upstream.status < 300 || upstream.status >= 400) break;

        const location = upstream.headers.get("Location");
        if (!location) {
          return new Response(JSON.stringify({
            error: "Upstream redirect has no Location header",
            upstreamStatus: upstream.status,
            sourceHost: finalTarget.hostname,
            redirectHop: hop
          }), { status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
        }

        let nextTarget;
        try { nextTarget = new URL(location, finalTarget); } catch {
          return new Response(JSON.stringify({ error: "Invalid upstream redirect URL", upstreamStatus: upstream.status }), {
            status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
          });
        }
        const approvedTarget = allowedTarget(nextTarget.toString());
        redirectTrace.push({
          fromHost: finalTarget.hostname,
          toHost: nextTarget.hostname,
          protocol: nextTarget.protocol,
          port: nextTarget.port || "",
          allowed: !!approvedTarget
        });
        if (!approvedTarget) {
          return new Response(JSON.stringify({
            error: "Upstream redirect destination is not allowlisted",
            upstreamStatus: upstream.status,
            redirectHost: nextTarget.hostname,
            redirectProtocol: nextTarget.protocol,
            redirectPort: nextTarget.port || "",
            redirectPath: nextTarget.pathname.slice(0, 160),
            redirectTrace
          }), { status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
        }
        if (hop === 3) {
          return new Response(JSON.stringify({ error: "Too many upstream redirects", redirectTrace }), {
            status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
          });
        }
        finalTarget = approvedTarget;
      }
    } catch (error) {
      return new Response(JSON.stringify({
        error: "Upstream connection failed",
        failureName: error && error.name ? error.name : "UnknownError",
        redirectTrace
      }), { status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" } });
    }

    if (!upstream || (upstream.status >= 300 && upstream.status < 400)) {
      return new Response(JSON.stringify({ error: "Upstream redirect could not be resolved", redirectTrace }), {
        status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
      });
    }

    const responseHeaders = new Headers(CORS);
    for (const key of ["Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"]) {
      const value = upstream.headers.get(key);
      if (value) responseHeaders.set(key, value);
    }
    const type = upstream.headers.get("Content-Type") || "";
    responseHeaders.set("X-Outdoor-Camera-Upstream-Status", String(upstream.status));
    responseHeaders.set("X-Outdoor-Camera-Upstream-Host", finalTarget.hostname);
    responseHeaders.set("X-Outdoor-Camera-Upstream-Content-Type", type.slice(0, 120));
    responseHeaders.set("X-Outdoor-Camera-Cache", "BYPASS");
    responseHeaders.set("Cache-Control", "no-store");

    const isPlaylist = /\.m3u8(?:$|\?)/i.test(finalTarget.pathname) ||
      /!hls/i.test(finalTarget.pathname) ||
      type.toLowerCase().includes("mpegurl") || type.toLowerCase().includes("vnd.apple");
    const isMediaSegment = /\.(?:ts|m4s|mp4|aac|m4a|mp3)$/i.test(finalTarget.pathname) ||
      /^video\//i.test(type) || /^audio\//i.test(type) ||
      /application\/octet-stream/i.test(type);

    if (isPlaylist && request.method !== "HEAD" && upstream.status === 200) {
      let body = await upstream.text();

      // ITS signed HLS endpoints may return the actual manifest URL as plain text.
      const embeddedUrl = body.trim();
      if (/^https?:\/\//i.test(embeddedUrl) && !/^#EXTM3U/m.test(body)) {
        let embeddedTarget = allowedTarget(embeddedUrl);
        if (!embeddedTarget) {
          return new Response(JSON.stringify({ error: "ITS embedded stream URL is not allowlisted" }), {
            status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
          });
        }
        let embeddedResponse;
        for (let hop = 0; hop <= 3; hop++) {
          embeddedResponse = await fetch(embeddedTarget.toString(), { method: "GET", headers, redirect: "manual" });
          if (embeddedResponse.status < 300 || embeddedResponse.status >= 400) break;
          const location = embeddedResponse.headers.get("Location");
          if (!location) break;
          let next;
          try { next = new URL(location, embeddedTarget); } catch { break; }
          const approved = allowedTarget(next.toString());
          if (!approved || hop === 3) {
            return new Response(JSON.stringify({ error: "ITS embedded stream redirect is not allowed", redirectHost: next.hostname }), {
              status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
            });
          }
          embeddedTarget = approved;
        }
        if (!embeddedResponse || embeddedResponse.status !== 200) {
          return new Response(JSON.stringify({ error: "ITS embedded stream manifest request failed", upstreamStatus: embeddedResponse ? embeddedResponse.status : null }), {
            status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
          });
        }
        finalTarget = embeddedTarget;
        upstream = embeddedResponse;
        body = await embeddedResponse.text();
        responseHeaders.set("X-Outdoor-Camera-Upstream-Status", String(embeddedResponse.status));
        responseHeaders.set("X-Outdoor-Camera-Upstream-Host", finalTarget.hostname);
        responseHeaders.set("X-Outdoor-Camera-Upstream-Content-Type", (embeddedResponse.headers.get("Content-Type") || "").slice(0, 120));
      }
      if (!/^#EXTM3U/m.test(body)) {
        return new Response(JSON.stringify({ error: "ITS stream response is not an HLS manifest", upstreamHost: finalTarget.hostname, responsePreview: body.slice(0, 240) }), {
          status: 502, headers: { ...CORS, "Content-Type": "application/json; charset=utf-8" }
        });
      }
      // The manifest is rewritten to proxy its child URLs, so the origin Content-Length is no longer valid.
      responseHeaders.delete("Content-Length");
      responseHeaders.delete("Content-Range");
      responseHeaders.delete("Accept-Ranges");
      responseHeaders.set("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8");
      const ttl = 3;
      if (cacheableRequest) {
        responseHeaders.set("Cache-Control", `public, max-age=${ttl}, s-maxage=${ttl}`);
        responseHeaders.set("X-Outdoor-Camera-Cache", "MISS");
        responseHeaders.delete("Vary");
      }
      const response = new Response(rewritePlaylist(body, finalTarget), {
        status: upstream.status,
        headers: responseHeaders
      });
      if (cacheableRequest) {
        try { await streamCache.put(cacheKey, response.clone()); } catch { /* Do not interrupt playback if edge caching is unavailable. */ }
      }
      return response;
    }

    if (isMediaSegment && request.method === "GET" && upstream.status === 200 && cacheableRequest) {
      const ttl = 20;
      responseHeaders.set("Cache-Control", `public, max-age=${ttl}, s-maxage=${ttl}`);
      responseHeaders.set("X-Outdoor-Camera-Cache", "MISS");
        responseHeaders.delete("Vary");
    }

    const response = new Response(request.method === "HEAD" ? null : upstream.body, {
      status: upstream.status,
      headers: responseHeaders
    });
    if (isMediaSegment && request.method === "GET" && upstream.status === 200 && cacheableRequest) {
      try { await streamCache.put(cacheKey, response.clone()); } catch { /* Do not interrupt playback if edge caching is unavailable. */ }
    }
    return response;
  }
};
