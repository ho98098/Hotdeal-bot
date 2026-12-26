import sys, yaml
sys.path.insert(0, "..")
from dealbot.app import App
from dealbot.store import Store
class TG:
    chat_id="1"
    def __init__(s): s.sent=[]
    def send(s,t,links=None): s.sent.append(t); print("보냄:",t.replace("\n"," | "),links and [x[0] for x in links]); return 1
    def edit(s,*a,**k): return True
    def updates(s,*a): return []
cfg=yaml.safe_load(open("../config.yaml",encoding="utf-8"))
app=App(cfg,Store("t.db"),TG())
app.store.watch_add("하겐다즈 파인트")
for i in range(2):
    print("알림 수",app.run_once()); print(app.status_report())
for r in app.store.deals_since(1)[:12]: print(r[1:])
