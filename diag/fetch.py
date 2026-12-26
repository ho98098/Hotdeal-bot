import os, re, requests, time
H={"User-Agent":"Mozilla/5.0 (personal deal watcher)","Accept-Language":"ko-KR,ko;q=0.9"}
os.makedirs("out", exist_ok=True)
for n,u in [("robots","https://www.algumon.com/robots.txt"),("home","https://www.algumon.com/"),("ruli","https://bbs.ruliweb.com/market/board/1020/rss")]:
    try:
        r=requests.get(u,headers=H,timeout=20); open(f"out/{n}.txt","wb").write(r.content)
        t=re.search(r"<title>(.*?)</title>",r.text,re.S)
        print(n,r.status_code,len(r.content),r.url,r.headers.get("server"),t and t.group(1).strip()[:60])
        if n=="robots": print(r.text[:2500])
    except Exception as e: print(n,"ERR",str(e)[:200])
    time.sleep(3)
