#!/usr/bin/env python3
import glob, html, json, math, os, re, shutil, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.parse import quote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "public")
cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
NAME = cfg["site_name"]
esc = html.escape
NOW = datetime.now(timezone.utc)
PER_PAGE = 18
CHUNK = 1000

# ---------- numbered slots: AD_1.. / AUTO_AD_1..3 / META_1.. / HEAD_1.. / FOOT_1.. ----------
# Put them in GitHub: Settings > Secrets and variables > Actions (Secrets or Variables, both work).
RAW = {}
for _env in ("ALL_VARS", "ALL_SECRETS"):
    try:
        RAW.update({k.upper(): v for k, v in json.loads(os.environ.get(_env) or "{}").items()})
    except Exception:
        pass
for _k, _v in os.environ.items():
    RAW.setdefault(_k.upper(), _v)
SLOTS = {"AD": {}, "AUTO": {}, "META": {}, "HEAD": {}, "FOOT": {}}
for _k, _v in RAW.items():
    _m = re.fullmatch(r"(AUTO_AD|AD|META|HEAD|FOOT)_(\d+)", _k)
    if _m and str(_v).strip():
        SLOTS["AUTO" if _m.group(1) == "AUTO_AD" else _m.group(1)][int(_m.group(2))] = str(_v).strip()


def slots_html(kind):
    return "\n".join(SLOTS[kind][n] for n in sorted(SLOTS[kind]))


INDEXNOW_KEY = (RAW.get("INDEXNOW_KEY") or cfg.get("indexnow_key") or "").strip()
AD_MAP = cfg.get("ad_map", {})


def detect_site_url():
    """Use SITE_URL / config.json if it is a real address; otherwise work it out from the GitHub repository."""
    u = (RAW.get("SITE_URL") or cfg.get("site_url") or "").strip().rstrip("/")
    if u and "YOUR-" not in u.upper():
        return u
    if cfg.get("custom_domain"):
        return "https://" + cfg["custom_domain"].strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        host = f"{owner.lower()}.github.io"
        return f"https://{host}" if name.lower() == host else f"https://{host}/{name}"
    return "http://localhost:8000"


SITE = detect_site_url()
BASE = urlparse(SITE).path.rstrip("/")


def dt(s):
    d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def tidy(s):
    """Remove <angle brackets> the AI sometimes copies from its prompt template."""
    s = str(s).replace("<", "").replace(">", "").strip()
    s = re.sub(r"^\[(.*)\]$", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-") or "post"


def url(path=""):
    return f"{SITE}/{path}"


def href(path=""):
    return f"{BASE}/{path}"


def imgsrc(src):
    return src if src.startswith("http") else href(src.lstrip("/"))


def absimg(src):
    if not src:
        return url("assets/og-default.png")
    return src if src.startswith("http") else url(src.lstrip("/"))


def write(path, content):
    full = os.path.join(OUT, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(content)


# ---------- load posts ----------
posts = []
for f in glob.glob(os.path.join(ROOT, "posts", "*.json")):
    p = json.load(open(f, encoding="utf-8"))
    if p.get("draft"):
        continue
    p["slug"] = slugify(p.get("slug") or os.path.splitext(os.path.basename(f))[0])
    p["date"] = dt(p["date"])
    if p["date"] > NOW:
        continue
    p["updated"] = dt(p["updated"]) if p.get("updated") else p["date"]
    p.setdefault("category", "News")
    p.setdefault("author", (cfg.get("authors") or [NAME])[0])
    p.setdefault("description", "")
    p.setdefault("tags", [])
    p.setdefault("keywords", [])
    p.setdefault("faq", [])
    p.setdefault("sources", [])
    for _key in ("title", "description", "summary_heading"):
        if _key in p:
            p[_key] = tidy(p[_key])
    p["tags"] = [tidy(t) for t in p["tags"] if tidy(t)]
    p["keywords"] = [tidy(t) for t in p["keywords"] if tidy(t)]
    p["faq"] = [{"q": tidy(x["q"]), "a": tidy(x["a"])} for x in p["faq"]]
    p["body"] = p["body"].replace("&lt;", "").replace("&gt;", "")
    if p.get("summary"):
        p["summary"] = p["summary"].replace("&lt;", "").replace("&gt;", "")
    p["cslug"] = slugify(p["category"])
    p["path"] = f"news/{p['slug']}/"
    p["words"] = p.get("words") or len(re.sub(r"<[^>]+>", " ", p["body"]).split())
    p["minutes"] = max(1, round(p["words"] / 200))
    posts.append(p)
posts.sort(key=lambda p: p["date"], reverse=True)

cats = list(cfg["categories"])
for p in posts:
    if p["category"] not in cats:
        cats.append(p["category"])
by_cat = {}
for p in posts:
    by_cat.setdefault(p["cslug"], []).append(p)


# ---------- ads ----------
def slot_html(n, pos):
    code = SLOTS["AD"].get(n, "")
    if code:
        return f'<div class="ad ad-{pos}">{code}</div>'
    if cfg.get("show_ad_placeholders"):
        return f'<div class="ad ad-empty ad-{pos}">AD_{n} &middot; {pos}</div>'
    return ""


def ad(pos):
    n = AD_MAP.get(pos)
    return slot_html(n, pos) if isinstance(n, int) else ""


def inject_ads(content):
    """AD numbers listed in ad_map.in_article go after paragraph 2, 5, 8 ... (always keeping one paragraph after)."""
    nums = [n for n in AD_MAP.get("in_article", []) if SLOTS["AD"].get(n) or cfg.get("show_ad_placeholders")]
    if not nums:
        return content
    chunks = content.split("</p>")
    total = len(chunks) - 1
    out, k = [], 0
    for i, ch in enumerate(chunks):
        out.append(ch)
        if i < total:
            out.append("</p>")
            pos = i + 1
            if k < len(nums) and pos >= 2 and (pos - 2) % 3 == 0 and pos < total:
                out.append(slot_html(nums[k], "in_article"))
                k += 1
    return "".join(out)


def inject_auto_ads(content):
    """AUTO_AD_1..3 are placed automatically: spread through the article by its length, always between paragraphs."""
    ads = []
    for i in (1, 2, 3):
        code = SLOTS["AUTO"].get(i, "")
        if code:
            ads.append(f'<div class="ad ad-auto">{code}</div>')
        elif cfg.get("show_ad_placeholders"):
            ads.append(f'<div class="ad ad-empty ad-auto">AUTO_AD_{i}</div>')
    ends = [m.end() for m in re.finditer(r"</p>", content)]
    total = len(ends)
    if not ads or total < 3:
        return content
    fracs = {1: [0.5], 2: [0.35, 0.75], 3: [0.25, 0.55, 0.85]}[len(ads)]
    picks, last = [], 0
    for fr in fracs:
        n = max(last + 2, round(total * fr), 2)
        if n >= total:
            break
        picks.append(n)
        last = n
    for n, code in reversed(list(zip(picks, ads))):
        pos = ends[n - 1]
        content = content[:pos] + code + content[pos:]
    return content


DISQUS = (RAW.get("DISQUS_SHORTNAME") or "").strip()
GISCUS = {k: (RAW.get("GISCUS_" + k) or "").strip() for k in ("REPO", "REPO_ID", "CATEGORY", "CATEGORY_ID")}
LAZY_JS = ('(function(){var b=document.getElementById("comments"),d=0;function l(){if(d)return;d=1;__LOAD__}'
           'if("IntersectionObserver" in window){new IntersectionObserver(function(e,o){if(e[0].isIntersecting){l();o.disconnect();}},'
           '{rootMargin:"400px"}).observe(b);}else{l();}})();')


def comments_html(p):
    """Comments load only when the reader scrolls to them, so they never slow the page. Set DISQUS_SHORTNAME or the GISCUS_* variables."""
    if DISQUS:
        load = ('window.disqus_config=function(){this.page.url=' + json.dumps(url(p["path"])) +
                ';this.page.identifier=' + json.dumps(p["slug"]) + ';};var s=document.createElement("script");s.src=' +
                json.dumps(f"https://{DISQUS}.disqus.com/embed.js") + ';s.async=1;document.body.appendChild(s);')
        inner = '<div id="disqus_thread"></div>'
    elif all(GISCUS.values()):
        attrs = {"data-repo": GISCUS["REPO"], "data-repo-id": GISCUS["REPO_ID"], "data-category": GISCUS["CATEGORY"],
                 "data-category-id": GISCUS["CATEGORY_ID"], "data-mapping": "pathname", "data-strict": "0",
                 "data-reactions-enabled": "1", "data-emit-metadata": "0", "data-input-position": "top",
                 "data-theme": "preferred_color_scheme", "data-lang": "en"}
        load = ('var s=document.createElement("script");s.src="https://giscus.app/client.js";var a=' + json.dumps(attrs) +
                ';for(var k in a){s.setAttribute(k,a[k]);}s.crossOrigin="anonymous";s.async=true;b.appendChild(s);')
        inner = ""
    else:
        return ""
    js = LAZY_JS.replace("__LOAD__", load)
    return f'<section class="cmt" id="comments"><h2 class="h4">Comments</h2>{inner}</section><script>{js}</script>'


def sticky():
    n = AD_MAP.get("sticky_bottom")
    code = SLOTS["AD"].get(n, "") if isinstance(n, int) else ""
    if not code:
        return ""
    return (f'<div class="sticky" id="stk"><button type="button" aria-label="Close ad" '
            f'onclick="document.getElementById(\'stk\').remove()">&times;</button>{code}</div>')


# ---------- components ----------
CUSTOM_LOGO = os.path.exists(os.path.join(ROOT, "assets", "logo.png"))
LOGO_URL = url("assets/logo.png") if CUSTOM_LOGO else url("assets/brand-logo.png")


def logo_parts():
    main, sub = (cfg.get("logo_main") or "").strip(), (cfg.get("logo_sub") or "").strip()
    if main:
        return main.upper(), sub.upper()
    words = NAME.split()
    if len(words) >= 2:
        return " ".join(words[:-1]).upper(), words[-1].upper()
    return NAME.upper(), ""


def logo_html():
    if CUSTOM_LOGO:
        return f'<img src="{href("assets/logo.png")}" alt="{esc(NAME)} logo" height="48">'
    main, sub = logo_parts()
    sub_html = f"<i>{esc(sub)}</i>" if sub else ""
    return f'<span class="mark">{esc(NAME[:1].upper())}</span><span class="wm"><b>{esc(main)}</b>{sub_html}</span>'


def card(p, eager=False):
    img = ""
    if p.get("image"):
        wh = f' width="{p["image_width"]}" height="{p["image_height"]}"' if p.get("image_width") else ""
        load = 'fetchpriority="high"' if eager else 'loading="lazy"'
        img = f'<img src="{esc(imgsrc(p["image"]))}" alt="{esc(p.get("image_alt") or p["title"])}"{wh} {load}>'
    link = href(p["path"])
    return (f'<article class="card"><a class="thumb" href="{link}" tabindex="-1">{img}</a><div class="cb">'
            f'<a class="cat" href="{href("category/" + p["cslug"] + "/")}">{esc(p["category"])}</a>'
            f'<h3><a href="{link}">{esc(p["title"])}</a></h3><p>{esc(p["description"])}</p>'
            f'<time datetime="{p["date"].isoformat()}">{p["date"]:%B %d, %Y}</time></div></article>')


def cards_html(items):
    out = []
    for i, p in enumerate(items):
        out.append(card(p))
        if i == 5 and len(items) > 6:
            out.append(ad("in_feed"))
    return "".join(out)


def sidebar():
    latest = "".join(f'<li><a href="{href(p["path"])}">{esc(p["title"])}</a></li>' for p in posts[:6])
    cl = "".join(f'<li><a href="{href("category/" + slugify(c) + "/")}">{esc(c)}</a></li>' for c in cats)
    return (f'<aside class="side">{ad("sidebar_top")}<section><h4>Latest</h4><ul>{latest}</ul></section>'
            f'<section><h4>Categories</h4><ul>{cl}</ul></section>{ad("sidebar_bottom")}</aside>')


PAGES = {
    "about": ("About Us", f"<p>{esc(NAME)} explains the news. For every important story we gather facts from several reputable outlets, check them against each other and present the key points, the background and what is still unknown in plain language.</p><p>Our goal is to help readers understand what is happening and why it matters.</p>"),
    "editorial-policy": ("Editorial Policy", f"<p>Stories on {esc(NAME)} are produced with the help of automated tools and are based on facts reported by named, reputable news outlets. Every article lists its sources at the bottom. Numbers and direct quotes that cannot be matched to a source are removed before publication.</p><p>We aim to attribute clearly, separate confirmed facts from open questions and update or correct articles when new information appears.</p>"),
    "corrections": ("Corrections", f'<p>If you find a mistake, please email <a href="mailto:{esc(cfg["contact_email"])}">{esc(cfg["contact_email"])}</a> with the article link and the problem. Confirmed errors are corrected and the article is marked as updated.</p>'),
    "contact": ("Contact Us", f'<p>For questions, corrections or advertising enquiries, email us at <a href="mailto:{esc(cfg["contact_email"])}">{esc(cfg["contact_email"])}</a>.</p>'),
    "privacy-policy": ("Privacy Policy", f"<p>{esc(NAME)} respects your privacy. We may use cookies and third-party services such as Google Analytics and Google AdSense. Google and its partners use cookies to serve ads based on your visits to this and other websites. You can opt out of personalised advertising at <a href='https://www.google.com/settings/ads'>Google Ads Settings</a>. We do not knowingly collect personal data beyond what is needed to operate the site.</p>"),
    "terms": ("Terms of Use", f"<p>By using {esc(NAME)} you agree to use the content for personal, non-commercial purposes. Content may not be copied or republished without permission.</p>"),
    "disclaimer": ("Disclaimer", f"<p>The information on {esc(NAME)} is provided for general information only. We try to keep it accurate but make no guarantees. It is not professional, legal, medical or financial advice.</p>"),
}

SIDEBAR = sidebar()
NAV = "".join(f'<a href="{href("category/" + slugify(c) + "/")}">{esc(c)}</a>' for c in cats)
FOOTER = (f'<footer class="ft">{ad("footer")}<div class="wrap"><nav>'
          + "".join(f'<a href="{href(k + "/")}">{v[0]}</a>' for k, v in PAGES.items())
          + f'<a href="{href("latest/")}">All news</a><a href="{href("rss.xml")}">RSS</a>'
          f'<a href="{href("sitemap.xml")}">Sitemap</a></nav>'
          f'<p>&copy; {NOW.year} {esc(NAME)}. All rights reserved.</p></div></footer>')
HOME_ICON = ('<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" '
             'd="M12 3l9 8h-3v9h-5v-6h-2v6H6v-9H3z"/></svg>')


def ticker():
    if not posts:
        return ""
    items = "".join(f'<a href="{href(p["path"])}">{esc(p["title"])}</a>' for p in posts[:8])
    dup = items.replace("<a ", '<a tabindex="-1" aria-hidden="true" ')
    return (f'<div class="ticker"><div class="wrap"><span class="tk">Latest</span>'
            f'<div class="tr"><div class="tt">{items}{dup}</div></div></div></div>')


TICKER = ticker()
HEAD_CODE = slots_html("META") + "\n" + slots_html("HEAD")
FOOT_CODE = slots_html("FOOT")


def layout(title, desc, path, body, image="", og_type="website", ld=None, noindex=False, extra_head="", preload=""):
    canon = url(path)
    robots = "noindex, follow" if noindex else "index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1"
    img = absimg(image)
    h = [f'<!DOCTYPE html><html lang="{cfg["language"]}"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f'<title>{esc(title)}</title><meta name="description" content="{esc(desc)}">',
         f'<link rel="canonical" href="{canon}"><meta name="robots" content="{robots}">',
         f'<meta name="theme-color" content="{cfg["theme_color"]}">',
         f'<meta property="og:site_name" content="{esc(NAME)}"><meta property="og:type" content="{og_type}">',
         f'<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}">',
         f'<meta property="og:url" content="{canon}"><meta property="og:image" content="{esc(img)}">',
         f'<meta property="og:locale" content="{cfg["language"]}">',
         '<meta name="twitter:card" content="summary_large_image">',
         f'<meta name="twitter:title" content="{esc(title)}"><meta name="twitter:description" content="{esc(desc)}">',
         f'<meta name="twitter:image" content="{esc(img)}">',
         f'<link rel="alternate" type="application/rss+xml" title="{esc(NAME)} RSS" href="{href("rss.xml")}">',
         f'<link rel="icon" href="{href("assets/favicon.png")}">{preload}{extra_head}',
         f'<link rel="stylesheet" href="{href("assets/style.css")}">']
    if cfg.get("twitter"):
        h.append(f'<meta name="twitter:site" content="@{esc(cfg["twitter"].lstrip("@"))}">')
    h.append(HEAD_CODE)
    org = {"@context": "https://schema.org", "@type": "NewsMediaOrganization", "name": NAME, "url": url(),
           "logo": {"@type": "ImageObject", "url": LOGO_URL}}
    for block in [ld] if isinstance(ld, dict) else (ld or []):
        h.append(f'<script type="application/ld+json">{json.dumps(block, ensure_ascii=False).replace("</", "<\\/")}</script>')
    h.append(f'<script type="application/ld+json">{json.dumps(org, ensure_ascii=False)}</script>')
    h.append('</head><body>')
    h.append(f'<header class="hd"><div class="topline"></div><div class="wrap top">'
             f'<a class="logo" href="{href()}" aria-label="{esc(NAME)} home">{logo_html()}</a>'
             f'<span class="date">{NOW:%A, %B %d, %Y}</span></div>'
             f'<nav class="nav" aria-label="Categories"><div class="wrap"><a class="home" href="{href()}">{HOME_ICON} Home</a>{NAV}</div></nav>'
             f'{TICKER}</header>')
    h.append(f'<div class="wrap">{ad("header")}{body}</div>{FOOTER}{sticky()}{FOOT_CODE}</body></html>')
    return "".join(h)


def pagination(base, n, pages):
    if pages <= 1:
        return ""

    def link(i, label=None):
        pth = base if i == 1 else f"{base}page/{i}/"
        cls = ' class="cur"' if i == n else ""
        return f'<a{cls} href="{href(pth)}">{label or i}</a>'

    nums = sorted({1, pages, *range(max(1, n - 2), min(pages, n + 2) + 1)})
    out, last = [], 0
    for i in nums:
        if i - last > 1:
            out.append("<span>&hellip;</span>")
        out.append(link(i))
        last = i
    prev = link(n - 1, "&laquo; Prev") if n > 1 else ""
    nxt = link(n + 1, "Next &raquo;") if n < pages else ""
    return f'<nav class="pager" aria-label="Pages">{prev}{"".join(out)}{nxt}</nav>'


def build_listing(items, base, title, heading, desc, extra_head=""):
    pages = max(1, math.ceil(len(items) / PER_PAGE))
    for n in range(1, pages + 1):
        chunk = items[(n - 1) * PER_PAGE:n * PER_PAGE]
        path = base if n == 1 else f"{base}page/{n}/"
        suffix = f" - Page {n}" if n > 1 else ""
        body = (f'<div class="grid2"><main><h1 class="ph">{esc(heading)}{suffix}</h1><div class="cards">'
                f'{cards_html(chunk) or "<p>No articles yet.</p>"}</div>'
                f'{pagination(base, n, pages)}</main>{SIDEBAR}</div>')
        write(path + "index.html", layout(f"{title}{suffix} | {NAME}", desc, path, body, noindex=not items,
                                          extra_head=extra_head))


# ---------- pages ----------
def build_home():
    if not posts:
        body = "<p>No articles yet.</p>"
    else:
        hero = card(posts[0], eager=True).replace('class="card"', 'class="card hero"')
        more = f'<p class="more"><a href="{href("latest/")}">More news &raquo;</a></p>' if len(posts) > 25 else ""
        body = (f'<h1 class="sr">{esc(NAME)} - {esc(cfg["tagline"])}</h1><div class="grid2"><main>{hero}'
                f'<div class="cards">{cards_html(posts[1:25])}</div>{more}</main>{SIDEBAR}</div>')
    ld = {"@context": "https://schema.org", "@type": "WebSite", "name": NAME, "url": url(),
          "description": cfg["description"], "inLanguage": cfg["language"]}
    write("index.html", layout(f'{NAME} - {cfg["tagline"]}', cfg["description"], "", body, ld=ld))


def neighbours(p):
    lst = by_cat[p["cslug"]]
    i = lst.index(p)
    rel = []
    for k in (1, -1, 2, -2, 3, -3):
        j = i + k
        if 0 <= j < len(lst) and len(rel) < 4:
            rel.append(lst[j])
    return rel, (lst[i - 1] if i > 0 else None), (lst[i + 1] if i + 1 < len(lst) else None)


def share_html(p):
    u, t = quote(url(p["path"]), safe=""), quote(p["title"], safe="")
    items = [("X", f"https://twitter.com/intent/tweet?url={u}&text={t}"),
             ("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={u}"),
             ("WhatsApp", f"https://wa.me/?text={t}%20{u}"),
             ("Telegram", f"https://t.me/share/url?url={u}&text={t}"),
             ("Email", f"mailto:?subject={t}&body={u}")]
    links = "".join(f'<a href="{esc(h)}" target="_blank" rel="noopener nofollow">{n}</a>' for n, h in items)
    return f'<p class="share"><span>Share:</span>{links}</p>'


def build_post(p):
    content = inject_auto_ads(inject_ads(p["body"]))
    figure, preload = "", ""
    if p.get("image"):
        wh = f' width="{p["image_width"]}" height="{p["image_height"]}"' if p.get("image_width") else ""
        cap = f'<figcaption>Image: {esc(p["image_credit"])}</figcaption>' if p.get("image_credit") else ""
        figure = (f'<figure><img src="{esc(imgsrc(p["image"]))}" alt="{esc(p.get("image_alt") or p["title"])}"{wh} '
                  f'fetchpriority="high">{cap}</figure>')
        preload = f'<link rel="preload" as="image" href="{esc(imgsrc(p["image"]))}">'
    summary = ""
    if p.get("summary"):
        summary = f'<div class="sum"><p><strong>{esc(p.get("summary_heading") or "In short")}</strong></p>{p["summary"]}</div>'
    sources = ""
    if p["sources"]:
        links = ", ".join(f'<a href="{esc(s["url"])}" target="_blank" rel="noopener">{esc(s["name"])}</a>' for s in p["sources"])
        sources = f'<p class="src">Compiled from {len(p["sources"])} sources: {links}</p>'
    tags = "".join(f'<span>#{esc(t)}</span>' for t in p["tags"])
    related, newer, older = neighbours(p)
    rel = (f'<section class="rel"><h2 class="h4">Related reading</h2><div class="cards">'
           f'{"".join(card(x) for x in related)}</div></section>') if related else ""
    pn = ""
    if newer or older:
        pn = ('<nav class="pn" aria-label="More in this section">'
              + (f'<a href="{href(older["path"])}">&laquo; {esc(older["title"])}</a>' if older else "<span></span>")
              + (f'<a href="{href(newer["path"])}">{esc(newer["title"])} &raquo;</a>' if newer else "<span></span>") + "</nav>")
    upd = f' &middot; Updated {p["updated"]:%B %d, %Y}' if p["updated"] != p["date"] else ""
    body = (f'<div class="grid2"><main><nav class="bc" aria-label="Breadcrumb"><a href="{href()}">Home</a> &rsaquo; '
            f'<a href="{href("category/" + p["cslug"] + "/")}">{esc(p["category"])}</a></nav>'
            f'<article class="post"><h1>{esc(p["title"])}</h1>'
            f'<p class="meta">By {esc(p["author"])} &middot; <time datetime="{p["date"].isoformat()}">{p["date"]:%B %d, %Y}</time>'
            f'{upd} &middot; {p["minutes"]} min read</p>{ad("below_title")}{figure}{summary}{share_html(p)}'
            f'<div class="body">{content}</div>{ad("end_of_article")}{sources}<p class="tags">{tags}</p>{pn}</article>{comments_html(p)}{rel}</main>{SIDEBAR}</div>')
    kws = p["keywords"] or p["tags"]
    article = {
        "@context": "https://schema.org", "@type": "NewsArticle",
        "mainEntityOfPage": {"@type": "WebPage", "@id": url(p["path"])},
        "headline": p["title"][:110], "description": p["description"],
        "image": [absimg(p.get("image"))], "thumbnailUrl": absimg(p.get("image")),
        "datePublished": p["date"].isoformat(), "dateModified": p["updated"].isoformat(),
        "author": {"@type": cfg.get("author_type", "Organization"), "name": p["author"], "url": url("about/")},
        "publisher": {"@type": "Organization", "name": NAME, "logo": {"@type": "ImageObject", "url": LOGO_URL}},
        "articleSection": p["category"], "keywords": ", ".join(kws), "wordCount": p["words"],
        "inLanguage": cfg["language"], "isAccessibleForFree": True,
        "isPartOf": {"@type": "WebSite", "name": NAME, "url": url()},
        "speakable": {"@type": "SpeakableSpecification", "cssSelector": ["h1", ".sum"]}}
    if p["sources"]:
        article["citation"] = [{"@type": "CreativeWork", "name": s["name"], "url": s["url"]} for s in p["sources"]]
    ld = [article, {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": url()},
        {"@type": "ListItem", "position": 2, "name": p["category"], "item": url(f"category/{p['cslug']}/")},
        {"@type": "ListItem", "position": 3, "name": p["title"], "item": url(p["path"])}]}]
    if len(p["faq"]) >= 2:
        ld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q["q"], "acceptedAnswer": {"@type": "Answer", "text": q["a"]}} for q in p["faq"][:5]]})
    size = (f'<meta property="og:image:width" content="{p["image_width"]}"><meta property="og:image:height" content="{p["image_height"]}">'
            if p.get("image_width") else "")
    extra = (f'<meta name="author" content="{esc(p["author"])}">'
             f'<meta name="keywords" content="{esc(", ".join(kws))}">{size}'
             f'<meta property="article:published_time" content="{p["date"].isoformat()}">'
             f'<meta property="article:modified_time" content="{p["updated"].isoformat()}">'
             f'<meta property="article:section" content="{esc(p["category"])}">'
             + "".join(f'<meta property="article:tag" content="{esc(t)}">' for t in p["tags"][:6]))
    write(p["path"] + "index.html", layout(f'{p["title"]} | {NAME}', p["description"], p["path"], body,
                                          image=p.get("image", ""), og_type="article", ld=ld,
                                          extra_head=extra, preload=preload))


def build_static():
    for k, (title, html_body) in PAGES.items():
        body = f'<main class="single"><h1 class="ph">{title}</h1><div class="body">{html_body}</div></main>'
        write(f"{k}/index.html", layout(f"{title} | {NAME}", f"{title} - {NAME}", f"{k}/", body))
    body = f'<main class="single"><h1 class="ph">Page not found</h1><p>Go back to the <a href="{href()}">homepage</a>.</p></main>'
    write("404.html", layout(f"Page not found | {NAME}", "Page not found", "404.html", body, noindex=True))


def rss_xml(items, title, link, self_path, desc):
    rows = "".join(
        f'<item><title>{esc(p["title"])}</title><link>{url(p["path"])}</link><guid isPermaLink="true">{url(p["path"])}</guid>'
        f'<pubDate>{format_datetime(p["date"])}</pubDate><category>{esc(p["category"])}</category>'
        f'<description>{esc(p["description"])}</description>'
        + (f'<enclosure url="{esc(absimg(p["image"]))}" type="image/webp" length="0"/>' if p.get("image") else "")
        + "</item>" for p in items[:40])
    return (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
            f'<title>{esc(title)}</title><link>{link}</link><description>{esc(desc)}</description>'
            f'<language>{cfg["language"]}</language><lastBuildDate>{format_datetime(NOW)}</lastBuildDate>'
            f'<atom:link href="{url(self_path)}" rel="self" type="application/rss+xml"/>'
            f'<atom:link href="https://pubsubhubbub.appspot.com/" rel="hub"/>{rows}</channel></rss>')


AI_BOTS_TRAIN = ["GPTBot", "ClaudeBot", "Google-Extended", "Applebot-Extended"]
AI_BOTS_SEARCH = ["OAI-SearchBot", "ChatGPT-User", "Claude-User", "PerplexityBot", "Perplexity-User"]


def build_feeds():
    main_urls = [(url(), NOW), (url("latest/"), NOW)] + [(url(f"category/{slugify(c)}/"), NOW) for c in cats] + \
                [(url(f"{k}/"), NOW) for k in PAGES]
    files = []

    def urlset(name, rows, image=False, news=False):
        ns = ' xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
        if image:
            ns += ' xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"'
        if news:
            ns += ' xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"'
        write(name, f'<?xml version="1.0" encoding="UTF-8"?><urlset{ns}>{"".join(rows)}</urlset>')
        files.append(name)

    urlset("sitemap-main.xml", [f"<url><loc>{esc(u)}</loc><lastmod>{d:%Y-%m-%d}</lastmod></url>" for u, d in main_urls])
    for n in range(0, len(posts), CHUNK):
        rows = []
        for p in posts[n:n + CHUNK]:
            im = f"<image:image><image:loc>{esc(absimg(p['image']))}</image:loc></image:image>" if p.get("image") else ""
            rows.append(f"<url><loc>{esc(url(p['path']))}</loc><lastmod>{p['updated'].isoformat()}</lastmod>{im}</url>")
        urlset(f"sitemap-posts-{n // CHUNK + 1}.xml", rows, image=True)
    recent = [p for p in posts if NOW - p["date"] < timedelta(hours=48)][:1000]
    rows = [(f"<url><loc>{esc(url(p['path']))}</loc><news:news><news:publication><news:name>{esc(NAME)}</news:name>"
             f"<news:language>{cfg['language']}</news:language></news:publication>"
             f"<news:publication_date>{p['date'].isoformat()}</news:publication_date>"
             f"<news:title>{esc(p['title'])}</news:title></news:news></url>") for p in recent]
    urlset("news-sitemap.xml", rows, news=True)
    idx = "".join(f"<sitemap><loc>{esc(url(f))}</loc><lastmod>{NOW:%Y-%m-%d}</lastmod></sitemap>" for f in files)
    write("sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{idx}</sitemapindex>')
    write("rss.xml", rss_xml(posts, NAME, url(), "rss.xml", cfg["description"]))
    for c in cats:
        s = slugify(c)
        write(f"category/{s}/rss.xml", rss_xml(by_cat.get(s, []), f"{c} - {NAME}", url(f"category/{s}/"),
                                              f"category/{s}/rss.xml", f"Latest {c} stories from {NAME}"))

    bots = ""
    if cfg.get("allow_ai_crawlers", True):
        bots = "".join(f"User-agent: {b}\nAllow: /\n\n" for b in AI_BOTS_TRAIN + AI_BOTS_SEARCH)
    else:
        bots = "".join(f"User-agent: {b}\nDisallow: /\n\n" for b in AI_BOTS_TRAIN)
        bots += "".join(f"User-agent: {b}\nAllow: /\n\n" for b in AI_BOTS_SEARCH)
    write("robots.txt", f"User-agent: *\nAllow: /\n\n{bots}Sitemap: {url('sitemap.xml')}\nSitemap: {url('news-sitemap.xml')}\n")

    llms = [f"# {NAME}", "", f"> {cfg['description']}", "", "## Sections"]
    llms += [f"- [{c}]({url('category/' + slugify(c) + '/')})" for c in cats]
    llms += ["", "## About", f"- [About]({url('about/')}): who we are", f"- [Editorial policy]({url('editorial-policy/')}): how stories are made and checked",
             f"- [Corrections]({url('corrections/')})", "", "## Latest articles"]
    llms += [f"- [{p['title']}]({url(p['path'])}): {p['description']}" for p in posts[:40]]
    write("llms.txt", "\n".join(llms) + "\n")

    if RAW.get("ADS_TXT", "").strip():
        write("ads.txt", RAW["ADS_TXT"].strip() + "\n")
    if INDEXNOW_KEY:
        write(f"{INDEXNOW_KEY}.txt", INDEXNOW_KEY)
    if cfg.get("custom_domain"):
        write("CNAME", cfg["custom_domain"] + "\n")
    write(".nojekyll", "")


def ping_all():
    recent = [url(p["path"]) for p in posts if NOW - p["date"] < timedelta(hours=6)][:100]
    if not recent:
        print("Ping: no recent posts")
        return
    if INDEXNOW_KEY:
        payload = json.dumps({"host": urlparse(SITE).netloc, "key": INDEXNOW_KEY, "keyLocation": url(f"{INDEXNOW_KEY}.txt"),
                              "urlList": recent}).encode()
        req = urllib.request.Request("https://api.indexnow.org/indexnow", payload,
                                     {"Content-Type": "application/json; charset=utf-8"})
        try:
            print("IndexNow status:", urllib.request.urlopen(req, timeout=20).status, "urls:", len(recent))
        except Exception as ex:
            print("IndexNow failed:", ex)
    else:
        print("IndexNow skipped (no INDEXNOW_KEY)")
    try:
        data = urllib.parse.urlencode({"hub.mode": "publish", "hub.url": url("rss.xml")}).encode()
        print("WebSub status:", urllib.request.urlopen("https://pubsubhubbub.appspot.com/", data, timeout=20).status)
    except Exception as ex:
        print("WebSub failed:", ex)


if __name__ == "__main__":
    if "--ping" in sys.argv:
        ping_all()
        sys.exit(0)
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    if os.path.isdir(os.path.join(ROOT, "assets")):
        shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(OUT, "assets"))
    build_home()
    for p in posts:
        build_post(p)
    for c in cats:
        s = slugify(c)
        feed = f'<link rel="alternate" type="application/rss+xml" title="{esc(c)} - {esc(NAME)}" href="{href("category/" + s + "/rss.xml")}">'
        build_listing(by_cat.get(s, []), f"category/{s}/", c, c,
                      f"Latest {c} stories, key facts and explainers from {NAME}.", extra_head=feed)
    build_listing(posts, "latest/", "Latest News", "Latest News", f"All the latest news and explainers from {NAME}.")
    build_static()
    build_feeds()
    print(f"Built {len(posts)} posts, {len(cats)} categories -> {OUT}")
