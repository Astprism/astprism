# -*- coding: utf-8 -*-
"""Parsing and key-information extraction."""
import copy
import hashlib
import html
import re
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote

from lxml import html as LH

DATE_RE = re.compile(r"(20\d{2})\s*[年./\-]\s*(\d{1,2})\s*[月./\-]\s*(\d{1,2})\s*日?")
MD_RE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")
CN_NUM = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

SKIP_TAGS = {"script", "style", "noscript", "iframe", "nav", "header", "footer", "aside", "form", "svg"}
BLOCK_TAGS = {
    "p", "div", "section", "article", "li", "ul", "ol", "tr", "td", "th", "table", "tbody",
    "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr", "blockquote", "pre", "center", "dd", "dt",
}


def norm_space(s):
    if not s:
        return ""
    s = s.replace("\u00a0", " ").replace("\u3000", " ").replace("\u200b", "").replace("\ufeff", "")
    s = re.sub(r"[\t\r\f\v ]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def absolute(base, href):
    if not href:
        return ""
    href = href.strip()
    if href.startswith(("javascript:", "#", "mailto:", "tel:")):
        return ""
    try:
        return urljoin(base, href)
    except Exception:
        return ""


def valid_date(s):
    if not s:
        return ""
    m = re.match(r"(20\d{2})-(\d{2})-(\d{2})$", s)
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 1 <= mo <= 12 and 1 <= d <= 31:
        return "%04d-%02d-%02d" % (y, mo, d)
    return ""


def date_from_text(text):
    if not text:
        return ""
    m = DATE_RE.search(text)
    if m:
        return valid_date("%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))))
    return ""


def date_from_url(url):
    if not url:
        return ""
    patterns = [
        r"/(20\d{2})/(\d{1,2})/(\d{1,2})/",
        r"/(20\d{2})(\d{2})/(?:t|art_)?(20\d{2})(\d{2})(\d{2})",
        r"/(20\d{2})-(\d{2})/(\d{1,2})/article_",
        r"/(20\d{2})(\d{2})/(\d{1,2})/",
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            g = m.groups()
            if len(g) == 5:
                y, mo, d = g[2], g[3], g[4]
            else:
                y, mo, d = g[0], g[1], g[2]
            return valid_date("%s-%02d-%02d" % (y, int(mo), int(d)))
    return ""


def canonical_url(url):
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
        query = parts.query
        if query:
            kept = []
            for pair in query.split("&"):
                k = pair.split("=", 1)[0].lower()
                if k.startswith("utm_") or k in ("spm", "from", "source"):
                    continue
                kept.append(pair)
            query = "&".join(kept)
        # WeChat links are case sensitive in the path; keep path as is.
        path = parts.path.rstrip("/") or "/"
        return urlunsplit((parts.scheme or "https", parts.netloc.lower(), path, query, ""))
    except Exception:
        return url.strip()


def notice_id(url):
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()[:12]


def _title(a):
    t = a.get("title") or "".join(a.itertext())
    return norm_space(t)


def _near_date(a, base_url):
    own = norm_space(" ".join([a.get("title") or "", "".join(a.itertext())]))
    d = date_from_text(own)
    if d:
        return d
    node = a
    for _ in range(4):
        node = node.getparent()
        if node is None or not isinstance(node.tag, str):
            break
        tag = node.tag.lower()
        if tag in ("body", "html"):
            break
        anchors = node.xpath(".//a[@href]")
        if len(anchors) > 10:
            break
        txt = norm_space(node.text_content())
        if len(txt) > 380:
            break
        d = date_from_text(txt)
        if d:
            return d
    return date_from_url(base_url)


def _matches(title, feed):
    include = feed.get("include") or ""
    exclude = feed.get("exclude") or ""
    if include and not re.search(include, title, re.I):
        return False
    if exclude and re.search(exclude, title, re.I):
        return False
    return True


def _clean_title(t):
    t = norm_space(t)
    t = re.sub(r"^[\[【(（]?\d{4}[-年./]\d{1,2}[-月./]\d{1,2}日?[\]】)）]?\s*", "", t)
    t = re.sub(r"\s+20\d{2}[-年./]\d{1,2}[-月./]\d{1,2}日?\s*$", "", t)
    return t.strip(" -|·")


def parse_list_generic(doc, base_url, feed, year_start):
    """Return (items, next_url)."""
    items = []
    seen = set()
    for a in doc.xpath("//a[@href]"):
        href = a.get("href", "").strip()
        url = absolute(base_url, href)
        if not url or not url.startswith(("http://", "https://")):
            continue
        title = _clean_title(_title(a))
        if len(title) < 4 or len(title) > 160:
            continue
        if not _matches(title, feed):
            continue
        d = _near_date(a, base_url)
        if not d:
            d = date_from_url(url)
        if not d:
            if not feed.get("date_from_detail"):
                continue
        elif d < year_start:
            continue
        key = url.split("#")[0]
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": title, "url": key, "date": d})
    page_max_date = ""
    for a in doc.xpath("//a[@href]"):
        d0 = _near_date(a, base_url) or date_from_url(absolute(base_url, a.get("href", "")))
        if d0 and d0 > page_max_date:
            page_max_date = d0
    next_url = ""
    for a in doc.xpath("//a[@href]"):
        label = norm_space(a.get("title") or "".join(a.itertext()))
        if label in ("下一页", "下页", "next", "Next", "›", ">") or (a.get("rel") or "").lower() == "next":
            nxt = absolute(base_url, a.get("href", ""))
            if nxt and nxt.startswith("http") and nxt.rstrip("#") != base_url.rstrip("#"):
                next_url = nxt
                break
    return items, next_url, page_max_date


def parse_list_lnrsks(doc, base_url, feed, year_start):
    items = []
    seen = set()
    nodes = doc.xpath('//*[contains(concat(" ", normalize-space(@class), " "), " kaoshilist ")]')
    for node in nodes:
        a_list = node.xpath('.//*[contains(@class,"kaoshilistrighttitle")]//a[@href]')
        if not a_list:
            continue
        a = a_list[0]
        url = absolute(base_url, a.get("href", ""))
        if not url:
            continue
        title = _clean_title(_title(a))
        if len(title) < 4 or not _matches(title, feed):
            continue
        mmdd = node.xpath('.//*[contains(@class,"kaoshilistlefttop1")]/text()')
        yyyy = node.xpath('.//*[contains(@class,"kaoshilistleftbottom1")]/text()')
        d = ""
        if mmdd and yyyy:
            m = re.match(r"(\d{1,2})-(\d{1,2})", norm_space(mmdd[0]))
            y = re.search(r"20\d{2}", norm_space(yyyy[0]))
            if m and y:
                d = valid_date("%s-%02d-%02d" % (y.group(0), int(m.group(1)), int(m.group(2))))
        if not d:
            d = _near_date(a, base_url) or date_from_url(url)
        if not d or d < year_start:
            continue
        key = url.split("#")[0]
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": title, "url": key, "date": d})
    # pagination: tail link gives page count
    tail = doc.xpath('//a[@title="尾页"]/@href')
    pages = []
    if tail:
        tail_url = absolute(base_url, tail[0])
        m = re.match(r"^(.*?)(\d+)_(\d+)\.html$", tail_url)
        if m:
            prefix, alias, total = m.group(1), m.group(2), int(m.group(3))
            for i in range(2, min(total, 80) + 1):
                pages.append(prefix + alias + "_" + str(i) + ".html")
    if not pages:
        nxt = ""
        for a in doc.xpath('//a[@href]'):
            if (a.get("title") or "").strip() == "下一页":
                nxt = absolute(base_url, a.get("href", ""))
                break
        if nxt:
            pages.append(nxt)
            # limited sequential fallback handled by caller via next page chain
    return items, pages


def list_needs_more(page_items, year_start):
    if not page_items:
        return False
    dates = [it["date"] for it in page_items if it.get("date")]
    return bool(dates) and max(dates) >= year_start


def _remove_noise(root):
    for el in root.xpath(".//script|.//style|.//noscript|.//iframe|.//svg|.//nav|.//header|.//footer|.//aside|.//form"):
        el.drop_tree()


def sanitize_text(txt):
    txt = re.sub(r"<[^>]{1,400}>", "", txt or "")
    txt = re.sub(r"\$\{[^}]{0,300}\}", "", txt)
    txt = html.unescape(txt)
    txt = txt.replace("\xa0", " ").replace("\u3000", " ")
    txt = re.sub(r"[ \t\r\f\v]+", " ", txt)
    txt = re.sub(r"\n[ \t]+", "\n", txt)
    txt = re.sub(r"\n{2,}", "\n", txt)
    return txt.strip()


def html_to_text(root):
    parts = []

    def walk(el):
        tag = el.tag.lower() if isinstance(el.tag, str) else ""
        if tag in SKIP_TAGS:
            tail = el.tail
            if tail:
                parts.append(tail)
            return
        if tag in BLOCK_TAGS:
            parts.append("\n")
        if el.text:
            parts.append(el.text)
        for ch in el:
            walk(ch)
        if tag in ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article"):
            parts.append("\n")
        if el.tail:
            parts.append(el.tail)

    walk(root)
    txt = "".join(parts)
    # Some CMS pages ship template fragments as literal text (e.g. weirenjob).
    return sanitize_text(txt)


def clean_body_text(text, title=""):
    lines = []
    for raw in (text or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        if title and line == title:
            continue
        if line in ("首页", ">", ">>", "正文", "招聘公告", "通知公告", "公示公告"):
            continue
        if re.match(r"^(招聘公告|通知公告|公示公告)[>＞→]?$", line):
            continue
        if re.match(r"^(当前位置[：:]?|发布时间[：:]?|发布人[：:]?|来源[：:]?|作者[：:]?|浏览次数[：:]?|字号[：:]?|打印|分享到|关闭|扫一扫|原标题[：:]?|本网所发布|未经授权|点击👉|近期热门视频|更多国资央企精彩动态|尽在国资|—+\s*/?\s*END|责任编辑|校对|执行主编|内容来源)", line):
            continue
        if re.match(r"^\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?(\s+\d{1,2}:\d{2}(:\d{2})?)?$", line):
            continue
        if re.match(r"^>+\s*$", line):
            continue
        lines.append(line)
    dedup = []
    for line in lines:
        if not dedup or dedup[-1] != line:
            dedup.append(line)
    return "\n".join(dedup)


def _choose_root(doc):
    # WeChat
    for expr in ('//*[@id="js_content"]', '//*[@id="page-content"]'):
        found = doc.xpath(expr)
        if found:
            return found[0]
    selectors = [
        '//*[contains(@class,"TRS_Editor")]',
        '//*[@id="zoom"]',
        '//*[contains(@class,"article-content") or contains(@class,"article_content") or contains(@class,"articleCon")]',
        '//*[contains(@class,"news_content") or contains(@class,"content_txt") or contains(@class,"detail_content") or contains(@class,"zhengwen") or contains(@class,"xl-content")]',
        '//*[contains(@class,"article") and not(contains(@class,"list")) and not(contains(@class,"nav"))]',
        '//*[@id="content"]',
        '//*[contains(@class,"content") and not(contains(@class,"nav")) and not(contains(@class,"footer")) and not(contains(@class,"header"))]',
        '//*[@id="main"]',
    ]
    best = None
    best_score = 0
    for expr in selectors:
        for el in doc.xpath(expr):
            t = norm_space(el.text_content())
            n = len(re.findall(r"[\u4e00-\u9fff]", t))
            if n < 80:
                continue
            link_chars = sum(len(norm_space(a.text_content())) for a in el.xpath(".//a"))
            score = n - link_chars * 0.6
            if score > best_score:
                best, best_score = el, score
    if best is not None:
        return best
    # fallback: densest block
    for el in doc.xpath("//div|//article|//section|//td"):
        t = norm_space(el.text_content())
        n = len(re.findall(r"[\u4e00-\u9fff]", t))
        if n < 120 or n > 30000:
            continue
        link_chars = sum(len(norm_space(a.text_content())) for a in el.xpath(".//a"))
        score = n - link_chars * 0.8
        if score > best_score:
            best, best_score = el, score
    return best


def _sentences(text):
    text = text.replace("\r", "\n")
    parts = re.split(r"(?<=[。；;！!？?])\s*|\n+", text)
    out = []
    for p in parts:
        p = norm_space(p)
        if 6 <= len(p) <= 380:
            out.append(p)
    return out


def _truncate(s, n=150):
    s = norm_space(s)
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip("，,、；; ") + "…"


def _first_matching(sents, test, limit=1, maxlen=160, skip=None):
    out = []
    for s in sents:
        if skip and skip(s):
            continue
        if test(s):
            out.append(_truncate(s, maxlen))
            if len(out) >= limit:
                break
    return "；".join(out)


def extract_fields(text, title=""):
    text = norm_space(text or "")
    sents = _sentences(text)
    fields = {}

    # 报名时间
    dateish = re.compile(r"(\d{4}\s*年|\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[-/]\d{1,2}[-/]\d{1,2})")
    signup = _first_matching(
        sents,
        lambda s: "报名" in s and (("时间" in s) or ("至" in s) or ("截止" in s) or ("期限" in s)) and dateish.search(s),
        limit=1,
        maxlen=150,
    )
    if not signup:
        signup = _first_matching(
            sents,
            lambda s: ("报名时间" in s or "报名日期" in s) and (dateish.search(s) is not None or any(k in s for k in ("即日起", "截止", "长期", "招满", "另行通知"))),
            limit=1,
            maxlen=150,
        )
    if signup:
        fields["signup"] = signup

    # 招聘人数
    patterns = [
        r"(?:计划|拟)?(?:招聘|招录|选聘|引进|考录)(?!人员办法|办法|公告|简章|通知|方案|启事)[^。；\n]{0,40}?(\d+(?:\.\d+)?\s*(?:万)?\s*(?:名|人|个岗位))",
        r"(?:招聘人数|招录人数|计划人数|计划招聘人数|岗位数|招考人数)[^。；\n]{0,12}?(\d+(?:\.\d+)?\s*(?:万)?\s*(?:名|人|个))",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            fields["headcount"] = _truncate(m.group(0), 90)
            break

    # 学历
    degree_re = r"本科|大专|专科|硕士|博士|研究生|大学|高中|中专|学士"
    edu = _first_matching(
        sents,
        lambda s: ("学历" in s or "文化程度" in s) and re.search(degree_re, s) and not re.search(r"不要求|国外|海外|留学|上传|扫描件|各层次|专业目录|指导目录|参照|授予|教育部|现有职工|职工总数|人员占|全院|医院现有|医院占地", s),
        limit=1,
        maxlen=150,
    )
    if not edu:
        edu = _first_matching(
            sents,
            lambda s: ("学历" in s or "文化程度" in s) and re.search(degree_re, s) and not re.search(r"不要求|国外|海外|留学|上传|扫描件|各层次|专业目录|指导目录|参照|授予|教育部", s),
            limit=1,
            maxlen=150,
        )
    if not edu:
        edu = _first_matching(
            sents,
            lambda s: ("学位" in s) and re.search(degree_re, s) and not re.search(r"周岁|年龄|不超过|专业目录|指导目录|参照|授予|教育部|上传|扫描件|各层次|不要求|国外|海外|留学", s),
            limit=1,
            maxlen=150,
        )
    if edu:
        fields["education"] = edu

    # 专业
    major = _first_matching(
        sents,
        lambda s: "专业" in s and "专业技术人员" not in s and not re.search(r"调整学历|降低进入门槛|工作年限", s) and (
            bool(re.search(r"专业(?:要求|条件|目录|类别|不限|相符|对口|设置)", s)) or
            bool(re.search(r"所学专业[^。；\n]{0,20}(?:相符|对口|要求|不限)", s))
        ),
        limit=1,
        maxlen=150,
    )
    if not major:
        major = _first_matching(sents, lambda s: "专业要求" in s, limit=1, maxlen=150)
    if major:
        fields["major"] = major

    # 年龄
    age = _first_matching(
        sents,
        lambda s: ("年龄" in s or "周岁" in s) and re.search(r"\d{1,2}\s*周岁", s) and re.search(r"以下|以上|不超过|以内|及以下", s),
        limit=1,
        maxlen=140,
    )
    if not age:
        age = _first_matching(sents, lambda s: "年龄" in s or "周岁" in s, limit=1, maxlen=140)
    if age:
        fields["age"] = age

    # 报名方式
    method = _first_matching(sents, lambda s: "报名方式" in s, limit=1, maxlen=140)
    if not method:
        method = _first_matching(
            sents,
            lambda s: any(k in s for k in ("网上报名", "现场报名", "报名网站", "电子邮箱", "发送至", "邮箱报名")),
            limit=1,
            maxlen=140,
        )
    if method:
        fields["method"] = method

    # 考试时间
    exam = _first_matching(
        sents,
        lambda s: ("笔试时间" in s or "考试时间" in s or ("笔试" in s and "时间" in s)) and (dateish.search(s) is not None or "另行通知" in s),
        limit=1,
        maxlen=140,
    )
    m = re.search(r"(?:公共科目)?笔试时间[^。；\n]{0,25}[:：]\s*([^。；\n]{0,110}?(?:\d{4}\s*年|\d{1,2}\s*月\s*\d{1,2}\s*日|\d{1,2}[:：]\d{2}|上午|下午)[^。；\n]{0,80})", text)
    if m:
        exam = _truncate("笔试时间：" + m.group(1), 150)
    if exam:
        fields["exam"] = exam

    # 其他条件
    other = _first_matching(
        sents,
        lambda s: re.search(r"应届|户籍|工作经历|中共党员|资格证书|服务期|最低服务年限|应届毕业生|同等条件|退役军人", s) is not None,
        limit=2,
        maxlen=140,
        skip=lambda s: s in (fields.get("education", ""), fields.get("age", ""), fields.get("major", "")) or ("周岁" in s or "年龄" in s or "学历" in s or "学位" in s),
    )
    if other:
        fields["other"] = other

    # remove redundant near-duplicates
    seen = set()
    cleaned = {}
    for k, v in fields.items():
        v2 = norm_space(v)
        if not v2 or v2 in seen:
            continue
        seen.add(v2)
        cleaned[k] = v2
    return cleaned


def extract_summary(text, title=""):
    lines = [norm_space(x) for x in (text or "").split("\n")]
    lines = [x for x in lines if len(x) >= 12]
    title_norm = norm_space(title)
    for line in lines:
        if title_norm and (line == title_norm or title_norm in line or line in title_norm and len(line) > 10):
            continue
        if re.search(r"^(发布时间|来源|作者|浏览次数|字号|打印|分享|扫一扫|原标题|本网所发布|未经授权|点击👉|近期热门视频|更多国资央企精彩动态|尽在国资央企|—+\s*/?\s*END|责任编辑|校对|执行主编|内容来源)", line):
            continue
        if re.match(r"^20\d{2}[-年./]\d{1,2}[-月./]\d{1,2}日?$", line):
            continue
        sents = _sentences(line)
        if sents:
            return _truncate("".join(sents[:2]), 170)
    return ""


def extract_attachments(root, base_url, extra_scan=None):
    out = []
    seen = set()
    exts = re.compile(r"\.(pdf|xlsx?|docx?|zip|rar|7z|csv)(?:\?|$)", re.I)
    names = re.compile(r"附件|职位表|岗位表|岗位信息|报名表|登记表|推荐表|简章|计划表|汇总表|需求表|条件表|目录|一览表")
    targets = list(root.xpath(".//a[@href]")) if root is not None else []
    if extra_scan is not None:
        targets += list(extra_scan.xpath(".//a[@href]"))
    for a in targets:
        href = a.get("href", "").strip()
        url = absolute(base_url, href)
        if not url.startswith(("http://", "https://")):
            continue
        label = norm_space("".join(a.itertext())) or unquote(url.rsplit("/", 1)[-1])
        if exts.search(url) or names.search(label):
            key = url.split("#")[0]
            if key in seen:
                continue
            seen.add(key)
            out.append({"name": _truncate(label, 80) or unquote(url.rsplit("/", 1)[-1]), "url": key})
            if len(out) >= 14:
                break
    return out


def extract_publish_date(doc, text, url):
    for expr in (
        '//meta[@name="PubDate"]/@content',
        '//meta[@name="pubdate"]/@content',
        '//meta[@property="article:published_time"]/@content',
        '//meta[@name="publishdate"]/@content',
    ):
        vals = doc.xpath(expr)
        if vals:
            d = date_from_text(vals[0])
            if d:
                return d
    d = date_from_text((text or "")[:800])
    if d:
        return d
    return date_from_url(url)


def extract_detail(text, url, fallback_title="", fallback_date="", forced_root=None):
    """Return dict with title,date,summary,fields,attachments,body,pdf,error."""
    doc = LH.fromstring(text)
    root = forced_root if forced_root is not None else _choose_root(doc)
    meta_date = extract_publish_date(doc, text, url)
    if root is None:
        body = ""
    else:
        root = copy.deepcopy(root)
        _remove_noise(root)
        body = clean_body_text(html_to_text(root), fallback_title)
    attachments = extract_attachments(root, url, doc if root is not None else None)
    fields = extract_fields(body, fallback_title)
    summary = extract_summary(body, fallback_title)
    return {
        "title": fallback_title,
        "date": fallback_date or meta_date,
        "summary": summary,
        "fields": fields,
        "attachments": attachments,
        "body": body[:4000],
        "pdf": False,
        "error": "",
    }


def pdf_detail(url, fallback_title="", fallback_date=""):
    return {
        "title": fallback_title,
        "date": fallback_date,
        "summary": "该公告以 PDF 文件发布，请点击“查看官方原文”阅读完整岗位要求。",
        "fields": {},
        "attachments": [{"name": "官方原文 PDF", "url": url}],
        "body": "",
        "pdf": True,
        "error": "",
    }


def assign_categories(title, feed):
    cats = [feed.get("category", "")]
    extras = feed.get("extra") or {}
    for cat, pattern in extras.items():
        if pattern and re.search(pattern, title, re.I):
            if cat not in cats:
                cats.append(cat)
    return [c for c in cats if c]


def kind_from_title(title):
    for k in ("补充公告", "更正公告", "简章", "报考指南", "指南", "招聘公告", "招考公告", "公告", "通知", "公示"):
        if k in title:
            return k
    if "招聘" in title or "招考" in title or "选调" in title:
        return "招聘"
    return "信息"
