# -*- coding: utf-8 -*-
"""Collect recruitment announcements for Liaoning from official sources."""
import json
import os
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from collector import extract as E  # noqa: E402
from collector.fetch import fetch  # noqa: E402

CST = timezone(timedelta(hours=8))
SOURCES = os.path.join(ROOT, "sources")
DATA = os.path.join(ROOT, "data")
WEB_DATA = os.path.join(ROOT, "web", "data")
STORE_PATH = os.path.join(DATA, "store.json")
EXTRACT_VERSION = 6
LOG_PATH = os.path.join(DATA, "collect.log")


def now_cst():
    return datetime.now(CST)


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj, compact=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


class Log:
    def __init__(self):
        self.lines = []

    def add(self, msg):
        line = "%s %s" % (now_cst().strftime("%H:%M:%S"), msg)
        self.lines.append(line)
        try:
            print(line.encode("ascii", "replace").decode("ascii"))
        except Exception:
            pass

    def save(self):
        os.makedirs(DATA, exist_ok=True)
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines) + "\n")


LOG = Log()


def year_window():
    now = now_cst()
    year = now.year
    return now, year, "%04d-01-01" % year, now.strftime("%Y-%m-%d")


def in_window(date, year_start, today):
    return bool(date) and year_start <= date <= today


def fetch_feed_lnrsks(feed, year_start, today):
    url = feed["url"]
    res = fetch(url, timeout=20)
    if not res["ok"]:
        return [], {"channel": feed["channel"], "url": url, "ok": False, "error": res["error"], "pages": 0, "found": 0}
    doc = E.LH.fromstring(res["text"])
    items, pages = E.parse_list_lnrsks(doc, res["url"], feed, year_start)
    all_items = list(items)
    pages = pages[: int(feed.get("max_pages", 25))]
    total_pages = len(pages) + 1
    # fetch pages in batches so an old year can stop early
    batch = 6
    for start in range(0, len(pages), batch):
        chunk = pages[start:start + batch]

        def one(p):
            r = fetch(p, timeout=20)
            if not r["ok"]:
                return p, [], r["error"]
            d = E.LH.fromstring(r["text"])
            its, _ = E.parse_list_lnrsks(d, r["url"], feed, year_start)
            return p, its, ""

        got_any = False
        with ThreadPoolExecutor(max_workers=min(6, len(chunk))) as ex:
            for p, its, err in ex.map(one, chunk):
                if its:
                    got_any = True
                all_items.extend(its)
        if not got_any:
            break
    # dedupe
    seen = set()
    out = []
    for it in all_items:
        if not in_window(it["date"], year_start, today):
            continue
        k = it["url"]
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out, {"channel": feed["channel"], "url": url, "ok": True, "error": "", "pages": total_pages, "found": len(out)}



def index_page_url(feed_url, n):
    """Return the n-th follow-up page URL for sites using index_N.html/shtml."""
    if n < 1:
        n = 1
    m = re.search(r"index\.(s?html?|htm)$", feed_url)
    if m:
        return re.sub(r"index\.(s?html?|htm)$", "index_%d.%s" % (n, m.group(1)), feed_url)
    base = feed_url if feed_url.endswith("/") else feed_url + "/"
    return base + "index_%d.html" % n


def fetch_feed_generic(feed, year_start, today):
    current = feed["url"]
    visited = set()
    items = []
    error = ""
    pages = 0
    max_pages = int(feed.get("max_pages", 20))
    while current and pages < max_pages and current not in visited:
        visited.add(current)
        res = fetch(current, timeout=20)
        pages += 1
        if not res["ok"]:
            if feed.get("pagination") == "index_html" and pages > 1:
                break
            error = res["error"]
            break
        try:
            doc = E.LH.fromstring(res["text"])
            page_items, next_url, page_max_date = E.parse_list_generic(doc, res["url"], feed, year_start)
        except Exception as e:  # noqa: BLE001
            error = "parse: %s" % e
            break
        page_items = [x for x in page_items if (not x.get("date")) or in_window(x["date"], year_start, today)]
        items.extend(page_items)
        # Lists are sorted newest first: once the raw page dates fall before this year, stop.
        if page_max_date and page_max_date < year_start:
            break
        if not next_url and feed.get("pagination") == "index_html":
            next_url = index_page_url(feed["url"], pages)
        if not next_url:
            break
        current = next_url
    seen = set()
    out = []
    for it in items:
        k = it["url"]
        if k in seen:
            continue
        seen.add(k)
        out.append(it)
    return out, {"channel": feed["channel"], "url": feed["url"], "ok": not error, "error": error, "pages": pages, "found": len(out)}


def _parse_scs_constant(text):
    hb = re.search(r'neu\.hb01Id\s*=\s*neu\.examSelect\s*\?\s*""\s*:\s*"([^"]+)"', text)
    if not hb:
        hb = re.search(r'neu\.hb01Id\s*=\s*"([^"]+)"', text)
    year = re.search(r'neu\.aae001\s*=\s*"([^"]+)"', text)
    title = re.search(r'neu\.ahb010\s*=\s*"([^"]+)"', text)
    return (hb.group(1) if hb else ""), (year.group(1) if year else ""), (title.group(1) if title else "")



CCB_LIST_API = ("http://job1.ccb.com/tran/WCCMainPlatV5?CCB_IBSVersion=V5&SERVLET_NAME=WCCMainPlatV5"
                "&TXCODE=NHR105&isAjaxRequest=true&isHomePageDisplay=1&isImpAnno=1")
CCB_DETAIL_API = ("http://job1.ccb.com/tran/WCCMainPlatV5?CCB_IBSVersion=V5&isAjaxRequest=true"
                  "&SERVLET_NAME=WCCMainPlatV5&TXCODE=NHR106&annoId=")


def fetch_feed_ccb(feed, year_start, today):
    url = feed["url"]
    r = fetch(url, timeout=25, headers={"Referer": "http://job.ccb.com/"})
    if not r["ok"]:
        return [], {"channel": feed["channel"], "url": url, "ok": False, "error": r["error"], "pages": 1, "found": 0}
    try:
        data = json.loads(r["text"])
    except Exception as e:  # noqa: BLE001
        return [], {"channel": feed["channel"], "url": url, "ok": False, "error": "json: %s" % e, "pages": 1, "found": 0}
    out = []
    for a in data.get("annoList") or []:
        title = E.norm_space(a.get("annoTitle") or "")
        aid = a.get("annoId") or ""
        date = (a.get("annoDate") or "")[:10]
        if not title or not aid:
            continue
        if not E._matches(title, feed):
            continue
        if not in_window(date, year_start, today):
            continue
        out.append({"title": title, "url": "http://job.ccb.com/cn/job/announcement.html?annoId=" + str(aid), "date": date, "ccb_anno_id": str(aid), "detail_kind": "ccb"})
    return out, {"channel": feed["channel"], "url": url, "ok": True, "error": "", "pages": 1, "found": len(out)}


def fetch_feed_scs(feed, year_start, today):
    out = []
    status = {"channel": feed["channel"], "url": feed["url"], "ok": False, "error": "", "pages": 1, "found": 0}
    const_url = "http://dl.scs.gov.cn/pp/gkweb/core/web/ui/js/core/core-constant.js"
    r = fetch(const_url, timeout=20, headers={"Referer": "http://bm.scs.gov.cn/pp/gkweb/core/web/ui/business/home/gkhome.html"})
    if not r["ok"]:
        status["error"] = "core-constant: " + r["error"]
        return out, status
    hb, exam_year, topic_title = _parse_scs_constant(r["text"])
    if not hb:
        status["error"] = "hb01Id not found"
        return out, status
    api = "http://dl.scs.gov.cn/api/gkhome/article/" + hb
    r = fetch(api, timeout=25, headers={"Referer": "http://bm.scs.gov.cn/pp/gkweb/core/web/ui/business/home/gkhome.html"})
    if not r["ok"]:
        status["error"] = "article api: " + r["error"]
        return out, status
    try:
        data = json.loads(r["text"])
    except Exception as e:  # noqa: BLE001
        status["error"] = "article json: %s" % e
        return out, status
    groups = data.get("articleGroupList") or []
    # Prefer groups that are actually recruitment announcements/notices.
    wanted = []
    for g in groups:
        gt = (g.get("title") or "").strip()
        if any(k in gt for k in ("招考公告", "重要通知", "公告", "通知")):
            wanted.append(g)
    if not wanted:
        wanted = groups
    include = feed.get("include") or "招考|考试录用|公告|通知|指南|简章|报名"
    exclude = feed.get("exclude") or "成绩|面试|体检|公示|拟录|名单|违纪|违规|准考证|报名确认|缴费|打印|查询|提示|提醒"
    seen = set()
    for g in wanted:
        for a in (g.get("articleList") or []):
            title = E.norm_space(a.get("articleTitle") or "")
            if not title:
                continue
            if not re.search(include, title, re.I):
                continue
            if re.search(exclude, title, re.I):
                continue
            ms = a.get("pstrtime")
            date = ""
            if isinstance(ms, (int, float)):
                try:
                    date = datetime.fromtimestamp(ms / 1000, CST).strftime("%Y-%m-%d")
                except Exception:
                    date = ""
            if not in_window(date, year_start, today):
                continue
            aid = a.get("id") or ""
            if not aid:
                continue
            url = "http://bm.scs.gov.cn/pp/gkweb/core/web/ui/business/article/articledetail.html?articleId=" + aid
            if url in seen:
                continue
            seen.add(url)
            out.append({
                "title": title,
                "url": url,
                "date": date,
                "scs_id": aid,
                "detail_kind": "scs",
                "extra_attachments": [],
                "scs_hb": hb,
                "scs_year": exam_year,
            })
    # attach the official position table / brochure files to the main announcement
    try:
        ro = fetch("http://dl.scs.gov.cn/api/gkhome/others/" + hb, timeout=20, headers={"Referer": "http://bm.scs.gov.cn/pp/gkweb/core/web/ui/business/home/gkhome.html"})
        if ro["ok"]:
            others = json.loads(ro["text"]).get("resList") or []
            atts = []
            for x in others:
                rid = x.get("resResourceId") or ""
                name = x.get("resourceName") or ""
                if not rid or not name:
                    continue
                atts.append({"name": name, "url": "http://dl.scs.gov.cn/download/" + rid})
            for it in out:
                if re.search(r"考试录用公务员公告|招考简章", it["title"]):
                    it["extra_attachments"] = list(atts)
    except Exception:
        pass
    status["ok"] = True
    status["found"] = len(out)
    status["pages"] = len(wanted)
    return out, status


def fetch_details(item, existing):
    """Return a detail dict for one item, reusing accumulated data when valid."""
    now = now_cst().strftime("%Y-%m-%d %H:%M:%S")
    # reuse previous extraction if still valid and title unchanged
    if existing and existing.get("detail_fetched"):
        same_title = (existing.get("title") or "") == item.get("title")
        has_detail = bool(existing.get("body") or existing.get("fields") or existing.get("pdf"))
        if (same_title and not existing.get("detail_error") and existing.get("url") == item.get("url")
                and (has_detail or existing.get("extract_version") == EXTRACT_VERSION)):
            raw_body = existing.get("body", "")
            body = E.clean_body_text(E.sanitize_text(raw_body), existing.get("title", ""))
            fields = existing.get("fields", {})
            summary = existing.get("summary", "")
            if body:
                fields = E.extract_fields(body, existing.get("title", ""))
                summary = E.extract_summary(body, existing.get("title", ""))
            elif raw_body:
                # The stored body was only page template / footer text; do not keep its old summary.
                fields = {}
                summary = ""
            d = {
                "body": body,
                "fields": fields,
                "attachments": existing.get("attachments", []),
                "summary": summary,
                "pdf": bool(existing.get("pdf")),
                "date": existing.get("date", ""),
                "detail_error": "",
                "detail_fetched": True,
                "detail_fetched_at": existing.get("detail_fetched_at", ""),
            }
            return d
    url = item["url"]
    if item.get("detail_kind") == "curated":
        return {
            "body": item.get("body", ""), "fields": item.get("fields", {}), "attachments": item.get("attachments", []),
            "summary": item.get("summary", ""), "pdf": False, "date": item.get("date", ""),
            "detail_error": "", "detail_fetched": True, "detail_fetched_at": now_cst().strftime("%Y-%m-%d %H:%M:%S"),
        }
    if urlsplit(url).path.lower().endswith(".pdf"):
        return pdf_result(url, item)
    try:
        if item.get("detail_kind") == "ccb":
            api = CCB_DETAIL_API + item["ccb_anno_id"]
            r = fetch(api, timeout=25, headers={"Referer": "http://job.ccb.com/"})
            if not r["ok"]:
                return error_result("建行详情接口失败：" + r["error"])
            data = json.loads(r["text"])
            content = data.get("annoContent") or ""
            if not content:
                return error_result("建行公告正文为空")
            wrapped = "<html><head><meta charset=\"utf-8\"></head><body><div id=\"zoom\">" + content + "</div></body></html>"
            d = E.extract_detail(wrapped, url, item["title"], item.get("date", ""))
            atts = []
            for a in data.get("attachList") or []:
                fp = a.get("filePath") or ""
                nm = a.get("file_Name") or ""
                if fp:
                    atts.append({"name": nm or "附件", "url": "http://job.ccb.com/tran/FileDownloadZPServlet?param=" + fp})
            if atts:
                d["attachments"] = atts + [x for x in d.get("attachments", []) if x["url"] not in {y["url"] for y in atts}]
            d["detail_error"] = ""
            d["detail_fetched"] = True
            d["detail_fetched_at"] = now
            return d
        if item.get("detail_kind") == "scs":
            api = "http://dl.scs.gov.cn/api/article/" + item["scs_id"]
            r = fetch(api, timeout=25, headers={"Referer": "http://bm.scs.gov.cn/pp/gkweb/core/web/ui/business/home/gkhome.html"})
            if not r["ok"]:
                return error_result("SCS详情接口失败：" + r["error"])
            data = json.loads(r["text"]).get("article") or {}
            content = data.get("content") or ""
            if not content:
                return error_result("SCS公告正文为空")
            wrapped = "<html><head><meta charset=\"utf-8\"></head><body><div id=\"zoom\">" + content + "</div></body></html>"
            d = E.extract_detail(wrapped, url, item["title"], item["date"])
            d["body"] = d.get("body", "")[:4000]
            if item.get("extra_attachments"):
                d["attachments"] = item["extra_attachments"] + [a for a in d["attachments"] if a["url"] not in {x["url"] for x in item["extra_attachments"]}]
            d["detail_error"] = ""
            d["detail_fetched"] = True
            d["detail_fetched_at"] = now
            return d
        r = fetch(url, timeout=30, max_bytes=7_000_000)
        if not r["ok"]:
            return error_result("抓取失败：" + r["error"])
        ctype = (r.get("content_type") or "").lower()
        if "pdf" in ctype or r["text"][:5] == "%PDF-":
            return pdf_result(r.get("url") or url, item)
        d = E.extract_detail(r["text"], r["url"], item["title"], item.get("date", ""))
        if item.get("extra_attachments"):
            d["attachments"] = item["extra_attachments"] + [a for a in d.get("attachments", []) if a["url"] not in {x["url"] for x in item["extra_attachments"]}]
        d["detail_error"] = ""
        d["detail_fetched"] = True
        d["detail_fetched_at"] = now
        return d
    except Exception as e:  # noqa: BLE001
        return error_result("解析失败：%s" % str(e)[:200])


def pdf_result(url, item):
    d = E.pdf_detail(url, item.get("title", ""), item.get("date", ""))
    d.update({"detail_error": "", "detail_fetched": True, "detail_fetched_at": now_cst().strftime("%Y-%m-%d %H:%M:%S")})
    return d


def error_result(msg):
    return {
        "body": "", "fields": {}, "attachments": [], "summary": "", "pdf": False,
        "detail_error": msg, "detail_fetched": False, "detail_fetched_at": "",
    }



def _richness(x):
    return (len(x.get("fields") or {}), len(x.get("body") or ""), len(x.get("attachments") or []))


def dedupe_items(items):
    """Merge same-title announcements that are mirrors across different channels
    (or mirror columns of the same site on the same day). Separate batches that
    reuse a generic title on different dates are kept apart."""
    groups = {}
    for it in items.values():
        key = re.sub(r"\s+", "", it.get("title", ""))
        if len(key) < 12:
            key += "|" + it.get("date", "")
        key += "|" + str(it.get("date", ""))[:4]
        groups.setdefault(key, []).append(it)
    out = []
    for key, group in groups.items():
        if len(group) == 1:
            out.append(group[0])
            continue
        clusters = []
        for it in sorted(group, key=lambda x: (x.get("date", ""), x.get("url", ""))):
            chset = set(it.get("channels") or [])
            placed = None
            for cl in clusters:
                dates = {x.get("date", "") for x in cl}
                chans = set()
                for x in cl:
                    chans |= set(x.get("channels") or [])
                if it.get("date") in dates or not (chset & chans):
                    placed = cl
                    break
            if placed is None:
                clusters.append([it])
            else:
                placed.append(it)
        for cl in clusters:
            if len(cl) == 1:
                out.append(cl[0])
                continue
            rep = dict(max(cl, key=_richness))
            channels = sorted(set().union(*[set(x.get("channels") or []) for x in cl]))
            cats = sorted(set().union(*[set(x.get("categories") or []) for x in cl]))
            dates = sorted([x.get("date", "") for x in cl if x.get("date")])
            fields = dict(rep.get("fields") or {})
            for x in cl:
                for k, v in (x.get("fields") or {}).items():
                    if not fields.get(k) or not k:
                        fields[k] = v
            atts, seen_atts = [], set()
            for x in cl:
                for a in x.get("attachments") or []:
                    u = a.get("url")
                    if u and u not in seen_atts:
                        seen_atts.add(u)
                        atts.append(a)
            if not rep.get("summary"):
                for x in cl:
                    if x.get("summary"):
                        rep["summary"] = x["summary"]
                        break
            if not rep.get("body"):
                longest = max(cl, key=lambda x: len(x.get("body") or ""))
                rep["body"] = longest.get("body", "")
            rep["channels"] = channels
            rep["categories"] = cats
            rep["fields"] = fields
            rep["attachments"] = atts
            if dates:
                rep["date"] = dates[0]
            rep["mirrors"] = [{"url": x.get("url"), "channel": x.get("channel"), "date": x.get("date")} for x in cl if x.get("url") != rep.get("url")]
            out.append(rep)
    return out


def main():
    started = now_cst()
    now, year, year_start, today = year_window()
    channels_doc = load_json(os.path.join(SOURCES, "channels.json"))
    feeds = load_json(os.path.join(SOURCES, "feeds.json"), [])
    curated = load_json(os.path.join(SOURCES, "curated.json"), [])
    if not channels_doc or not feeds:
        raise SystemExit("sources/channels.json or feeds.json missing")
    channels = {c["id"]: c for c in channels_doc["channels"]}
    categories = [c["key"] for c in channels_doc["categories"]]
    LOG.add("start year=%s window=%s..%s feeds=%s" % (year, year_start, today, len(feeds)))

    old_store = load_json(STORE_PATH, {"items": []})
    old_by_url = {}
    for it in (old_store.get("items") or []):
        if it.get("url"):
            old_by_url[it["url"]] = it

    # 1. collect list items from all feeds
    feed_status = []
    collected = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {}
        for feed in feeds:
            parser = feed.get("parser", "generic")
            if parser == "scs":
                futs[ex.submit(fetch_feed_scs, feed, year_start, today)] = feed
            elif parser == "ccb":
                futs[ex.submit(fetch_feed_ccb, feed, year_start, today)] = feed
            elif parser == "lnrsks":
                futs[ex.submit(fetch_feed_lnrsks, feed, year_start, today)] = feed
            else:
                futs[ex.submit(fetch_feed_generic, feed, year_start, today)] = feed
        for fut in as_completed(futs):
            feed = futs[fut]
            try:
                items, st = fut.result()
            except Exception as e:  # noqa: BLE001
                items, st = [], {"channel": feed["channel"], "url": feed["url"], "ok": False, "error": "worker: %s" % e, "pages": 0, "found": 0}
            st["category"] = feed.get("category", "")
            feed_status.append(st)
            for it in items:
                it["channel"] = feed["channel"]
                it["categories"] = E.assign_categories(it["title"], feed)
                it["feed_url"] = feed["url"]
                it["detail_kind"] = it.get("detail_kind", feed.get("detail", ""))
                if feed.get("date_from_detail"):
                    it["date_from_detail"] = True
                collected.append(it)
            LOG.add("feed %s %s found=%s pages=%s %s" % (feed["channel"], "OK" if st.get("ok") else "FAIL", st.get("found"), st.get("pages"), (st.get("error") or "")[:80]))

    # 2. merge by URL
    merged = {}
    for it in collected:
        if it.get("date") and not in_window(it.get("date", ""), year_start, today):
            continue
        key = it["url"]
        if key not in merged:
            merged[key] = dict(it)
        else:
            m = merged[key]
            m["channels"] = sorted(set(m.get("channels") or [m.get("channel")]) | set(it.get("channels") or [it.get("channel")]))
            if it.get("channel"):
                m.setdefault("channels", [])
            m["categories"] = sorted(set(m.get("categories", [])) | set(it.get("categories", [])))
            if len(it.get("title", "")) > len(m.get("title", "")):
                m["title"] = it["title"]
            if it.get("scs_id") and not m.get("scs_id"):
                m["scs_id"] = it["scs_id"]
                m["detail_kind"] = it.get("detail_kind", "scs")
            if it.get("extra_attachments") and not m.get("extra_attachments"):
                m["extra_attachments"] = it["extra_attachments"]
            if it.get("date") and (not m.get("date") or it["date"] > m["date"]):
                m["date"] = it["date"]
    for it in merged.values():
        it["channels"] = sorted(set([it.get("channel")] + list(it.get("channels") or [])) - {None, ""})
        it["categories"] = sorted(set(it.get("categories") or []))
    # Manually verified fallback entries for channels whose public pages intermittently block crawlers.
    curated_added = 0
    for c in curated or []:
        u = c.get("url")
        d = c.get("date", "")
        if not u or not d or not in_window(d, year_start, today):
            continue
        if u in merged:
            it = merged[u]
            for key in ("summary", "body"):
                if not it.get(key) and c.get(key):
                    it[key] = c[key]
            if not it.get("fields") and c.get("fields"):
                it["fields"] = c["fields"]
            if not it.get("attachments") and c.get("attachments"):
                it["attachments"] = c["attachments"]
            if not it.get("detail_fetched"):
                it["detail_kind"] = "curated"
            curated_added += 1
            continue
        cat = c.get("category") or (channels.get(c.get("channel"), {}) or {}).get("category", "")
        merged[u] = {
            "title": c.get("title", ""), "url": u, "date": d, "year": int(d[:4]),
            "channel": c.get("channel", ""), "channels": [c.get("channel", "")],
            "categories": [cat] if cat else [], "kind": E.kind_from_title(c.get("title", "")),
            "summary": c.get("summary", ""), "fields": c.get("fields", {}), "attachments": c.get("attachments", []),
            "body": c.get("body", ""), "pdf": False, "detail_kind": "curated",
            "detail_error": "", "detail_fetched": True, "detail_fetched_at": now_cst().strftime("%Y-%m-%d %H:%M:%S"),
        }
        curated_added += 1
    if curated_added:
        LOG.add("curated fallback items=%s" % curated_added)

    # A source can be temporarily unreachable (for example a WAF 412 on one CDB request).
    # Keep that source's previously collected current-year items instead of dropping them.
    failed_channels = set(s.get("channel") for s in feed_status if not s.get("ok"))
    preserved = 0
    if failed_channels:
        for old in old_store.get("items") or []:
            if old.get("url") and old.get("year") == year and (set(old.get("channels") or []) & failed_channels):
                if old["url"] not in merged:
                    merged[old["url"]] = dict(old)
                    preserved += 1
        if preserved:
            LOG.add("preserved current-year items from failed channels=%s (channels=%s)" % (preserved, ",".join(sorted(failed_channels))))
    LOG.add("unique in-window items=%s" % len(merged))

    # 3. fetch details (new or invalid) concurrently
    todo = [it for it in merged.values() if it["url"] not in old_by_url or True]  # all: method decides reuse
    new_count = 0
    detail_errors = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_details, it, old_by_url.get(it["url"])): it for it in merged.values()}
        for i, fut in enumerate(as_completed(futs), 1):
            it = futs[fut]
            try:
                d = fut.result()
            except Exception as e:  # noqa: BLE001
                d = error_result("worker: %s" % e)
            it.update(d)
            it["extract_version"] = EXTRACT_VERSION
            if not it.get("date") and d.get("date"):
                it["date"] = d["date"]
            if not d.get("detail_fetched"):
                detail_errors += 1
            if it["url"] not in old_by_url:
                new_count += 1
            if i % 25 == 0:
                LOG.add("details %s/%s errors=%s" % (i, len(futs), detail_errors))
    # drop items whose date could only come from the detail page and was not resolved
    for key in list(merged):
        it = merged[key]
        if not it.get("date") or not in_window(it["date"], year_start, today):
            del merged[key]
    before = len(merged)
    merged = {it["url"]: it for it in dedupe_items(merged)}
    LOG.add("details done total=%s new=%s errors=%s deduped=%s" % (len(futs), new_count, detail_errors, before - len(merged)))

    # 4. merge with previous store (keep archive of items no longer listed, but only current+previous years)
    # Current-year items are rebuilt from this run's full paginated crawl, so an item
    # that no longer matches the configured filters is dropped. Earlier years are archive.
    store_map = {}
    for it in old_store.get("items") or []:
        if it.get("url") and int(it.get("year") or 0) < year:
            store_map[it["url"]] = it
    for url, it in merged.items():
        it["year"] = int(it["date"][:4]) if it.get("date") else year
        it["kind"] = E.kind_from_title(it.get("title", ""))
        it["id"] = E.notice_id(url)
        it["fetched_at"] = it.get("detail_fetched_at") or now_cst().strftime("%Y-%m-%d %H:%M:%S")
        store_map[url] = it
    store_items = sorted(store_map.values(), key=lambda x: (x.get("date", ""), x.get("id", "")), reverse=True)
    write_json(STORE_PATH, {"items": store_items}, compact=True)

    # 5. build web data
    os.makedirs(WEB_DATA, exist_ok=True)
    notice_dir = os.path.join(WEB_DATA, "n")
    os.makedirs(notice_dir, exist_ok=True)

    channel_stats = []
    for cid, c in channels.items():
        c_feeds = [f for f in feeds if f["channel"] == cid]
        sts = [s for s in feed_status if s["channel"] == cid]
        c_items = [x for x in store_items if cid in (x.get("channels") or [])]
        channel_stats.append({
            "id": cid, "name": c["name"], "category": c["category"], "url": c["url"], "note": c.get("note", ""),
            "has_feed": bool(c_feeds),
            "ok": (any(s.get("ok") for s in sts) if sts else True),
            "errors": [s.get("error", "") for s in sts if not s.get("ok") and s.get("error")],
            "yearCount": sum(1 for x in c_items if x.get("year") == year),
            "latest": max([x.get("date", "") for x in c_items] or [""]),
        })

    stats = {
        "generatedAt": now_cst().strftime("%Y-%m-%d %H:%M:%S"),
        "generatedAtUtc": now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "year": year,
        "today": today,
        "schedule": ["08:30", "13:00"],
        "timezone": "Asia/Shanghai",
        "feeds": feed_status,
        "channels": channel_stats,
        "counts": {},
        "years": sorted({x.get("year") for x in store_items if x.get("year")}, reverse=True),
    }
    for y in stats["years"]:
        yitems = [x for x in store_items if x.get("year") == y]
        by_cat = {k: 0 for k in categories}
        for x in yitems:
            for k in x.get("categories") or []:
                if k in by_cat:
                    by_cat[k] += 1
        stats["counts"][str(y)] = {"total": len(yitems), "byCategory": by_cat}
    stats["total"] = len(store_items)
    stats["detailErrors"] = sum(1 for x in store_items if x.get("detail_error"))
    stats["newThisRun"] = new_count
    stats["okFeeds"] = sum(1 for s in feed_status if s.get("ok"))
    stats["failedFeeds"] = [s for s in feed_status if not s.get("ok")]
    feed_status = sorted(feed_status, key=lambda x: (x.get("channel", ""), x.get("url", "")))
    stats["feeds"] = feed_status
    stats["failedFeeds"] = sorted([s for s in feed_status if not s.get("ok")], key=lambda x: x.get("channel", ""))
    write_json(os.path.join(WEB_DATA, "meta.json"), stats)
    write_json(os.path.join(WEB_DATA, "channels.json"), channels_doc)

    # index for lists and search (current year items only are displayed by default; archive retained)
    index = []
    search = []
    used_ids = set()
    for it in store_items:
        used_ids.add(it["id"])
        cids = it.get("channels") or []
        cnames = [channels[c]["name"] for c in cids if c in channels]
        fields = it.get("fields") or {}
        entry = {
            "id": it["id"], "title": it["title"], "url": it["url"], "date": it.get("date", ""),
            "year": it.get("year"), "categories": it.get("categories") or [], "channels": cids,
            "kind": it.get("kind", ""), "summary": it.get("summary", ""), "fields": fields,
            "pdf": bool(it.get("pdf")), "hasError": bool(it.get("detail_error")),
            "attachments": len(it.get("attachments") or []),
        }
        index.append(entry)
        text_parts = [it.get("title", ""), " ".join(cnames), it.get("summary", "")]
        text_parts += list(fields.values())
        text_parts.append((it.get("body") or "")[:2200])
        search.append({
            "id": it["id"], "title": it["title"], "date": it.get("date", ""), "year": it.get("year"),
            "categories": it.get("categories") or [], "channels": cids,
            "text": " ".join([x for x in text_parts if x]),
        })
        detail = {
            "id": it["id"], "title": it["title"], "url": it["url"], "date": it.get("date", ""),
            "year": it.get("year"), "categories": it.get("categories") or [], "channels": cids,
            "kind": it.get("kind", ""), "summary": it.get("summary", ""), "fields": fields,
            "attachments": it.get("attachments") or [], "body": it.get("body", ""),
            "pdf": bool(it.get("pdf")), "detailError": it.get("detail_error", ""),
            "fetchedAt": it.get("detail_fetched_at", ""), "sourceNames": cnames,
        }
        write_json(os.path.join(notice_dir, it["id"] + ".json"), detail, compact=True)
    # remove detail files for announcements that are no longer in the store
    try:
        for fn in os.listdir(notice_dir):
            if fn.endswith(".json") and fn[:-5] not in used_ids:
                os.remove(os.path.join(notice_dir, fn))
    except Exception:
        pass
    # Keep these two large files timestamp-free so scheduled runs do not rewrite them
    # when no announcement changed. The timestamp lives in meta.json.
    write_json(os.path.join(WEB_DATA, "index.json"), {"items": index}, compact=True)
    write_json(os.path.join(WEB_DATA, "search.json"), {"items": search}, compact=True)

    # 6. report
    elapsed = (now_cst() - started).total_seconds()
    LOG.add("done items=%s new=%s detailErrors=%s failedFeeds=%s elapsed=%.1fs" % (len(store_items), new_count, detail_errors, len(stats["failedFeeds"]), elapsed))
    LOG.save()
    print("DONE items=%s new=%s detailErrors=%s failedFeeds=%s elapsed=%.1fs" % (len(store_items), new_count, detail_errors, len(stats["failedFeeds"]), elapsed))


if __name__ == "__main__":
    main()
