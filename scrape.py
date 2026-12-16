#!/usr/bin/env python3
# 抓取腾讯网「中国日报双语新闻」媒体主页（与公众号同步更新），生成 data.json
import json, re, sys, datetime
import requests
from bs4 import BeautifulSoup

MEDIA = "https://view.inews.qq.com/u/8QEf3X5d7YEcuznQ5wNx"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
MAX_ARTICLES = 12
ID_RE = re.compile(r"/(?:rain/)?a/(\d{8}[A-Za-z0-9]{4,})")


def get(url):
    r = requests.get(url, headers={"User-Agent": UA,
                                   "Accept-Language": "zh-CN,zh;q=0.9"}, timeout=25)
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


def list_links(html):
    out, seen = [], set()
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        m = ID_RE.search(href)
        if not m:
            continue
        art_id = m.group(1)
        if art_id in seen:
            continue
        title = a.get_text(" ", strip=True)
        if len(title) < 6:
            continue
        seen.add(art_id)
        out.append((art_id, title))
    if not out:
        for art_id in ID_RE.findall(html):
            if art_id not in seen:
                seen.add(art_id)
                out.append((art_id, ""))
    return out


def pick_body(soup):
    for kw in ({"id": "ArticleContent"}, {"class_": "content-article"},
               {"class_": "rich_media_content"}, {"class_": "article-content"},
               {"class_": "content"}):
        node = soup.find("div", **kw)
        if node and len(node.get_text(strip=True)) > 120:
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


def parse_article(art_id, title):
    url = "https://news.qq.com/rain/a/" + art_id
    soup = BeautifulSoup(get(url), "html.parser")
    if not title:
        h1 = soup.find("h1")
        title = h1.get_text(" ", strip=True) if h1 else art_id
        if not title:
            t = soup.find("title")
            title = t.get_text(strip=True) if t else art_id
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
    date = "%s-%s-%s" % (art_id[0:4], art_id[4:6], art_id[6:8])
    return {
        "id": art_id,
        "kind": kind,
        "title": title[:80],
        "sub": "",
        "sum": summary,
        "src": "\u4e2d\u56fd\u65e5\u62a5\u53cc\u8bed\u65b0\u95fb",
        "date": date,
        "url": url,
        "min": max(1, round(sum(len(b[0]) + len(b[1]) for b in blocks) / 600) or 1),
        "b": blocks,
    }


def main():
    now = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    try:
        html = get(MEDIA)
    except Exception as e:
        print("media page failed:", e)
        sys.exit(0)
    print("media page bytes:", len(html))
    links = list_links(html)
    print("links found:", len(links))
    if not links:
        print("NO LINKS. keep old data.json")
        sys.exit(0)
    items, seen = [], set()
    for art_id, title in links:
        if len(items) >= MAX_ARTICLES:
            break
        if art_id in seen:
            continue
        seen.add(art_id)
        try:
            art = parse_article(art_id, title)
        except Exception as e:
            print("skip", art_id, type(e).__name__)
            continue
        if len(art["b"]) < 2:
            print("thin", art_id)
            continue
        items.append(art)
    print("parsed:", len(items))
    if not items:
        print("nothing parsed, keep old data.json")
        sys.exit(0)
    data = {"updated": now.strftime("%Y-%m-%d %H:%M"), "items": items}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("wrote data.json,", len(items), "articles")


if __name__ == "__main__":
    main()
