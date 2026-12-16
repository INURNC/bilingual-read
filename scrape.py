#!/usr/bin/env python3
# 抓取中国日报网“双语新闻”栏目，生成 data.json 供 index.html 读取。
# 只依赖 requests + beautifulsoup4（workflow 里装）。
import json, re, datetime, sys
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE = "https://language.chinadaily.com.cn/news_bilingual"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MAX_ARTICLES = 12
ART_RE = re.compile(r"/a/\d{6}/\d{2}/WS[0-9a-fA-F]+\.html$")
CJK = re.compile(r"[\u4e00-\u9fff]")


def get(url):
    r = requests.get(url, headers={"User-Agent": UA}, timeout=25)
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
    soup = BeautifulSoup(html, "html.parser")
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not ART_RE.search(href):
            continue
        url = urljoin(BASE, href)
        if url in seen:
            continue
        title = a.get_text(" ", strip=True) or a.get("title", "")
        if len(title) < 6:
            continue
        seen.add(url)
        out.append((url, title))
    return out


def pick_body(soup):
    for sel in ({"id": "Content"}, {"class_": "article"}, {"class_": "content"}):
        node = soup.find("div", **sel)
        if node:
            return node
    return soup.body or soup


def parse_article(url, title):
    soup = BeautifulSoup(get(url), "html.parser")
    node = pick_body(soup)
    paras = []
    for p in node.find_all("p"):
        t = p.get_text(" ", strip=True)
        t = re.sub(r"\s+", " ", t)
        if len(t) < 20:
            continue
        if t.startswith(("Share", "Copyright", "\u4eacICP", "Source:")):
            continue
        paras.append(t)
    paras = paras[:40]
    blocks, has_zh, has_en = [], False, False
    i = 0
    while i < len(paras):
        cur = paras[i]
        if is_zh(cur):
            has_zh = True
            nxt = paras[i + 1] if i + 1 < len(paras) else ""
            if nxt and not is_zh(nxt) and len(nxt) > 20:
                has_en = True
                blocks.append([cur, nxt])
                i += 2
                continue
            blocks.append([cur, ""])
        else:
            has_en = True
            blocks.append(["", cur])
        i += 1
    if has_zh and has_en:
        kind = "dual"
    elif has_zh:
        kind = "zh"
    else:
        kind = "en"
    summary = ""
    for b in blocks:
        if b[0]:
            summary = b[0][:70]
            break
    return {
        "id": re.sub(r"\W+", "", url.split("/")[-1].replace(".html", ""))[:24],
        "kind": kind,
        "title": title[:80],
        "sub": "",
        "sum": summary,
        "src": "\u4e2d\u56fd\u65e5\u62a5\u7f51\u82f1\u8bed\u70b9\u6d25",
        "date": "",
        "url": url,
        "min": max(1, round(sum(len(b[0]) + len(b[1]) for b in blocks) / 600) or 1),
        "b": blocks,
    }


def main():
    today = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    try:
        links = list_links(get(BASE))
    except Exception as e:
        print("list failed:", e)
        sys.exit(0)
    if not links:
        print("list empty, keep old data.json")
        sys.exit(0)
    items, seen = [], set()
    for url, title in links:
        if len(items) >= MAX_ARTICLES:
            break
        try:
            art = parse_article(url, title)
        except Exception as e:
            print("skip", url, e)
            continue
        if not art["b"]:
            continue
        key = art["id"]
        if key in seen:
            continue
        seen.add(key)
        art["date"] = today.strftime("%Y-%m-%d")
        items.append(art)
    if not items:
        print("no article parsed, keep old data.json")
        sys.exit(0)
    data = {"updated": today.strftime("%Y-%m-%d %H:%M"), "items": items}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("wrote data.json,", len(items), "articles")


if __name__ == "__main__":
    main()
