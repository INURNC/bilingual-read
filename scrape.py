# 用无界面浏览器打开腾讯「中国日报双语新闻」媒体页，抓最新文章 -> data.json
# 首次运行会自己装 playwright + chromium，所以单文件即可，不用改 workflow。
import json, re, sys, time, subprocess, datetime

MEDIA = "https://view.inews.qq.com/u/8QEf3X5d7YEcuznQ5wNx"
MAX_ARTICLES = 12
ID_RE = re.compile(r"(20\d{6}[A-Za-z0-9]{8,})")


def ensure_playwright():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except Exception:
        pass
    print("installing playwright ...")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=False)
    subprocess.run([sys.executable, "-m", "playwright", "install", "--with-deps", "chromium"], check=False)
    from playwright.sync_api import sync_playwright
    return sync_playwright


def is_zh(t):
    ls = [c for c in t if c.isalpha() or "\u4e00" <= c <= "\u9fff"]
    if not ls:
        return False
    zh = len([c for c in t if "\u4e00" <= c <= "\u9fff"])
    return zh / len(ls) > 0.25


JS_PARAS = """() => {
  let best = null, n = 0;
  for (const d of document.querySelectorAll('div, article, section')) {
    const ps = d.querySelectorAll(':scope > p');
    if (ps.length < 2) continue;
    const t = d.innerText || '';
    if (t.length > n) { n = t.length; best = d; }
  }
  if (!best) return [];
  return Array.from(best.querySelectorAll('p'))
    .map(p => (p.innerText || '').replace(/\\s+/g, ' ').trim())
    .filter(t => t.length > 15);
}"""

JS_LINKS = """() => Array.from(document.querySelectorAll('a'))
  .map(a => [a.getAttribute('href') || '', (a.innerText || '').replace(/\\s+/g, ' ').trim()])
  .filter(x => x[0] && x[1].length > 5)"""


def build(aid, title, url, paras):
    blocks, hz, he, i = [], False, False, 0
    while i < len(paras):
        cur = paras[i]
        if is_zh(cur):
            hz = True
            nxt = paras[i + 1] if i + 1 < len(paras) else ""
            if nxt and not is_zh(nxt) and len(nxt) > 24:
                he = True
                blocks.append([cur, nxt])
                i += 2
                continue
            blocks.append([cur, ""])
        else:
            he = True
            blocks.append(["", cur])
        i += 1
    kind = "dual" if (hz and he) else ("zh" if hz else "en")
    summ = next((b[0][:70] for b in blocks if b[0]), "")
    return {
        "id": aid, "kind": kind, "title": title[:80], "sub": "", "sum": summ,
        "src": "\u4e2d\u56fd\u65e5\u62a5\u53cc\u8bed\u65b0\u95fb",
        "date": "%s-%s-%s" % (aid[:4], aid[4:6], aid[6:8]),
        "url": url,
        "min": max(1, round(sum(len(b[0]) + len(b[1]) for b in blocks) / 600) or 1),
        "b": blocks,
    }


def main():
    now = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    sync_playwright = ensure_playwright()
    items, seen = [], set()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        ctx = browser.new_context(
            user_agent=("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                        "Mobile/15E148 Safari/604.1"),
            viewport={"width": 390, "height": 844}, locale="zh-CN")
        page = ctx.new_page()
        try:
            resp = page.goto(MEDIA, wait_until="domcontentloaded", timeout=60000)
            print("media status:", resp.status if resp else None)
            for _ in range(5):
                page.mouse.wheel(0, 1600)
                time.sleep(1.0)
            pairs = page.evaluate(JS_LINKS)
            print("anchors:", len(pairs))
        except Exception as e:
            print("media failed:", type(e).__name__, str(e)[:120])
            pairs = []
        for href, title in pairs:
            if len(items) >= MAX_ARTICLES:
                break
            m = ID_RE.search(href)
            if not m:
                continue
            aid = m.group(1)
            if aid in seen or len(title) < 6:
                continue
            seen.add(aid)
            url = "https://news.qq.com/rain/a/" + aid
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=45000)
                time.sleep(0.8)
                paras = page.evaluate(JS_PARAS)
                paras = [p for p in paras if not p.startswith(("Share", "Copyright", "\u8d23\u4efb\u7f16\u8f91", "\u4e3e\u62a5"))][:60]
            except Exception as e:
                print("  skip", aid, type(e).__name__)
                continue
            if len(paras) < 3:
                print("  thin", aid, len(paras))
                continue
            art = build(aid, title, url, paras)
            items.append(art)
            print("  ok", art["date"], art["kind"], art["title"][:30])
        browser.close()
    if not items:
        print("FAILED: 浏览器里也没抓到文章，保留旧 data.json")
        sys.exit(1)
    data = {"updated": now.strftime("%Y-%m-%d %H:%M"), "items": items}
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print("SUCCESS:", len(items), "articles @", data["updated"])


if __name__ == "__main__":
    main()
