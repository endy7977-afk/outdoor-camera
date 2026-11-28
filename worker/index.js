const ALLOWED = [
  { host: "59-30-12-195.sslip.io", protocol: "http:", prefix: "/live/_definst_/", port: "1935" },
  { host: "konjiam.live.cdn.cloudn.co.kr", protocol: "http:", prefix: "/konjiam/", port: "" },
  { host: "muju.cache.cdn.cloudn.co.kr", protocol: "http:", prefix: "/mujuresort/", port: "" }
];

const CORS = {
  "Access-Control-Allow-Origin": "https://endy7977-afk.github.io",
  "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
  "Access-Control-Allow-Headers": "Range, Content-Type",
  "Access-Control-Expose-Headers": "Content-Length, Content-Range, Accept-Ranges",
  "Vary": "Origin"
};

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

export default {
  async fetch(request) {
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
    const target = allowedTarget(incoming.searchParams.get("url") || "");
    if (!target) return new Response("Target not allowed", { status: 403, headers: CORS });

    const headers = new Headers();
    const range = request.headers.get("Range");
    if (range) headers.set("Range", range);
    headers.set("User-Agent", "Mozilla/5.0 OutdoorCameraStreamProxy");

    let upstream;
    try {
      upstream = await fetch(target.toString(), {
        method: request.method,
        headers,
        redirect: "manual"
      });
    } catch {
      return new Response("Upstream connection failed", { status: 502, headers: CORS });
    }

    if (upstream.status >= 300 && upstream.status < 400) {
      return new Response("Upstream redirect blocked", { status: 502, headers: CORS });
    }

    const responseHeaders = new Headers(CORS);
    for (const key of ["Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"]) {
      const value = upstream.headers.get(key);
      if (value) responseHeaders.set(key, value);
    }
    responseHeaders.set("Cache-Control", "no-store");

    const type = upstream.headers.get("Content-Type") || "";
    const isPlaylist = /\.m3u8(?:$|\?)/i.test(target.pathname) ||
      type.includes("mpegurl") || type.includes("vnd.apple");
    if (isPlaylist && request.method !== "HEAD" && upstream.ok) {
      const body = await upstream.text();
      responseHeaders.set("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8");
      return new Response(rewritePlaylist(body, target), {
        status: upstream.status,
        headers: responseHeaders
      });
    }

    return new Response(request.method === "HEAD" ? null : upstream.body, {
      status: upstream.status,
      headers: responseHeaders
    });
  }
};
