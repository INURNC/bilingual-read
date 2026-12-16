#!/usr/bin/env python3
# 抓取「中国日报双语新闻」最新文章（腾讯新闻同源），生成 data.json
# 抓不到内容时退出码为 1，让 Actions 显示红叉，避免假绿。
import json, re, sys, datetime, urllib.parse
import requests
from bs4 import BeautifulSoup

MEDIA_ID = "8QEf3X5d7YEcuznQ5wNx"
SEARCH = "https://new.qq.com/search?query=" + urllib.parse.quote("中国日报双语新闻")
MEDIA = "https://view.inews.qq.com/u/" + MEDIA_ID
MAX_ARTICLES = 12

UA_MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
             "Mobile/15E148 Safari/604.1")
UA_DESK = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
           "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ID_RE = re.compile(r"(20\d{6}[A-Za-z0-9]{8,})")


def get(url, ua=UA_MOBILE):
    r = requests.get(url, headers={"User-Agent": ua,
                                   "Accept-Language": "zh-CN,zh;q=0.9"},
                     timeout=30)
    r.raise_for_status()
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding or "utf-8"
    return r.text


def is_zh(text):
    letters = [c for c in text if c.isalpha() or "\u4e00" <= c <= "\u9fff"]
    if not letters:
        return False
    zh = len([c for c in text if "\u4e00" <= c <= "\u9fff"])
    return zh / max(len(letters), 1) > 0.25


def anchor_pairs(html, brand=None):
    out, seen = [], set()
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        m = ID_RE.search(a["href"])
        if not m:
            continue
        title = a.get_text(" ", strip=True)
        if len(title) < 6:
            continue
        if brand:
            node, txt = a, ""
            for _ in range(4):
                if node is None:
                    break
                txt = node.get_text(" ", strip=True)
                if len(txt) > 30:
                    break
                node = node.parent
            if brand not in txt:
                continue
        if m.group(1) in seen:
            continue
        seen.add(m.group(1))
        out.append((m.group(1), title))
    return out


def json_pairs(html):
    """SPA 页面的初始数据：从 JSON 里抠出 id + 标题"""
    out, seen = [], set()
    pat = r'"(?:articleId|newsId|docid|id)"\s*:\s*"?(20\d{6}[A-Za-z0-9]{8,})'
    for m in re.finditer(pat, html):
        aid = m.group(1)
        if aid in seen:
            continue
        seg = html[max(0, m.start() - 900):m.end() + 900]
        tm = re.search(r'"(?:title|articleTitle|titleText)"\s*:\s*"(.{6,90}?)"', seg)
        if not tm:
            continue
        title = tm.group(1)
        if "\\u" in title:
            try:
                title = title.encode().decode("unicode_escape")
            except Exception:
                pass
        seen.add(aid)
        out.append((aid, title))
    return out


def pick_body(soup):
    for kw in ({"id": "ArticleContent"}, {"class_": "content-article"},
               {"class_": "article-content"}, {"class_": "content"}):
        node = soup.find("div", **kw)
        if node and len(node.get_text(strip=True)) > 150:
            return node
    best, best_len = None, 0
    for node in soup.find_all("div"):
        ps = node.find_all("p", recursive=False)
        if len(ps) < 2:
            continue
        n = len(node.get_text(strip=True))
        if n > best_len:
            best, best_len = node, n
    return best or soup.body or soup


def parse_article(aid, title):
    last = None
    for base in ("https://news.qq.com/rain/a/", "https://view.inews.qq.com/a/"):
        url = base + aid
        try:
            html = get(url, UA_MOBILE)
        except Exception as e:
            last = e
            continue
        soup = BeautifulSoup(html, "html.parser")
        if not title:
            h1 = soup.find("h1")
            title = h1.get_text(" ", strip=True) if h1 else aid
        node = pick_body(soup)
        paras = []
        for p in node.find_all("p"):
            t = re.sub(r"\s+", " ", p.get_text(" ", strip=True))
            if len(t) < 16:
                continue
            if t.startswith(("Share", "Copyright", "责任编辑", "举报", "打开APP")):
                continue
            paras.append(t)
        paras = paras[:60]
        if len(paras) >= 2:
            return build(aid, title, url, paras)
    if last:
        raise last
    raise RuntimeError("no body")


def build(aid, title, url, paras):
    blocks, has_zh, has_en = [], False, False
    i = 0
    while i < len(paras):
        cur = paras[i]
        if is_zh(cur):
            has_zh = True
            nxt = paras[i + 1] if i + 1 < len(paras) else ""
            if nxt and not is_zh(nxt) and len(nxt) > 24:
                has_en = True
                blocks.append([cur, nxt])
                i += 2
                continue
            blocks.append([cur, ""])
        else:
            has_en = True
            blocks.append(["", cur])
        i += 1
    kind = "dual" if (has_zh and has_en) else ("zh" if has_zh else "en")
    summary = ""
    for b in blocks:
        if b[0]:
            summary = b[0][:70]
            break
    date = "%s-%s-%s" % (aid[0:4], aid[4:6], aid[6:8])
    return {
        "id": aid,
        "kind": kind,
        "title": title[:80],
        "sub": "",
        "sum": summary,
        "src": "中国日报双语新闻",
        "date": date,
        "url": url,
        "min": max(1, round(sum(len(b[0]) + len(b[1]) for b in blocks) / 600) or 1),
        "b": blocks,
    }


def collect(pairs):
    items, seen = [], set()
    for aid, title in pairs:
        if len(items) >= MAX_ARTICLES:
            break
        if aid in seen:
            continue
        seen.add(aid)
        try:
            art = parse_article(aid, title)
        except Exception as e:
            print("  skip", aid, type(e).__name__, str(e)[:80])
            continue
        if len(art["b"]) < 2:
            print("  thin", aid)
            continue
        items.append(art)
        print("  ok", art["date"], art["kind"], art["title"][:34])
    return items


def main():
    now = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    items = []
    for name, url, ua in (("search", SEARCH, UA_DESK), ("media", MEDIA, UA_MOBILE)):
        print("== source:", name)
        try:
            html = get(url, ua)
        except Exception as e:
            print("  fetch failed:", type(e).__name__, str(e)[:100])
            continue
        print("  bytes:", len(html))
        pairs = anchor_pairs(html)
        if name == "search":
            branded = anchor_pairs(html, "中国日报双语新闻")
            print("  branded ids:", len(branded))
            if len(branded) >= 3:
                pairs = branded
        print("  anchor ids:", len(pairs))
        if len(pairs) < 3:
            jp = json_pairs(html)
            print("  json ids:", len(jp))
            if len(jp) > len(pairs):
                pairs = jp
        if not pairs:
            continue
        items = collect(pairs)
        if items:
            break
    if not items:
        print("FAILED: 没有抓到任何文章，保留旧 data.json")
        sys.exit(1)
    data = {"updated": now.strftime("%Y-%m-%d %H:%M"), "items": items}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("SUCCESS:", len(items), "篇新稿件，更新于", data["updated"])


if __name__ == "__main__":
    main()
