import os, sys, re, requests
sys.path.insert(0, "..")
from dealbot import market, sources
import yaml
os.makedirs("out", exist_ok=True)
qs = ["갤럭시 버즈3 프로", "하겐다즈 파인트"]
urls = [("danawa", market.URL, "query"), ("enuri_pc", market.ENURI_URLS[0], "keyword"), ("enuri_m", market.ENURI_URLS[1], "keyword"),
        ("danawa_m", "https://m.danawa.com/search", "keyword"), ("enuri_price", "https://price.enuri.com/search", "keyword")]
for i, q in enumerate(qs):
    for name, u, p in urls:
        try:
            r = requests.get(u, params={p: q}, headers=market.HEADERS, timeout=20)
            open(f"out/{name}{i}.html", "wb").write(r.content)
            t = re.search(r"<title>(.*?)</title>", r.text, re.S)
            n = len(market.parse_danawa(r.text)) if "danawa" in name else len(market.parse_enuri(r.text))
            print(name, i, r.status_code, len(r.content), r.url[:90], [h.status_code for h in r.history], "server=", r.headers.get("server"), "title=", t and t.group(1).strip()[:50], "parsed=", n)
        except Exception as e:
            print(name, i, "ERR", type(e).__name__, str(e)[:200])
cfg = yaml.safe_load(open("../config.yaml", encoding="utf-8"))
for s in cfg["sources"]:
    try: print("게시판", s["name"], len(sources.fetch_source(s)))
    except Exception as e: print("게시판", s["name"], "ERR", str(e)[:150])
