# -*- coding: utf-8 -*-
"""HTTP helpers for the Liaoning recruitment monitor."""
import gzip
import re
import ssl
import time
import urllib.error
import urllib.request
import zlib

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def _context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _decode(raw, content_type):
    enc = None
    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if m:
        enc = m.group(1)
    if not enc:
        head = raw[:4000].decode("ascii", errors="ignore")
        m = re.search(r"charset=['\"]?([\w-]+)", head, re.I)
        if m:
            enc = m.group(1)
    if not enc:
        enc = "utf-8"
    if enc.lower() in ("gb2312", "gbk"):
        enc = "gb18030"
    try:
        text = raw.decode(enc, errors="replace")
    except LookupError:
        text = raw.decode("utf-8", errors="replace")
    # Some pages declare utf-8 but are GBK.
    bad = text.count("\ufffd")
    if bad > 20 and enc.lower().startswith("utf"):
        alt = raw.decode("gb18030", errors="replace")
        if alt.count("\ufffd") < bad:
            text = alt
    return text


def fetch(url, timeout=25, headers=None, max_bytes=6_000_000, retries=2):
    """Fetch a URL and return a dict. Never raises on network errors."""
    h = {
        "User-Agent": USER_AGENT,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.5",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "close",
        "Upgrade-Insecure-Requests": "1",
    }
    if headers:
        h.update(headers)
    last_error = ""
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout, context=_context()) as resp:
                raw = resp.read(max_bytes + 1)
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                elif resp.headers.get("Content-Encoding") == "deflate":
                    try:
                        raw = zlib.decompress(raw)
                    except zlib.error:
                        raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                content_type = resp.headers.get("Content-Type", "")
                if len(raw) > max_bytes:
                    raw = raw[:max_bytes]
                text = _decode(raw, content_type)
                return {
                    "ok": True,
                    "status": resp.status,
                    "url": resp.geturl(),
                    "text": text,
                    "content_type": content_type,
                    "bytes": len(raw),
                    "error": "",
                }
        except urllib.error.HTTPError as e:
            last_error = "HTTP %s" % e.code
            # 4xx are not worth retrying except timeouts.
            if 400 <= e.code < 500:
                break
        except Exception as e:  # noqa: BLE001
            last_error = "%s: %s" % (type(e).__name__, e)
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    return {"ok": False, "status": 0, "url": url, "text": "", "content_type": "", "bytes": 0, "error": last_error}
