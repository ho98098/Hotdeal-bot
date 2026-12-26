import time
import pytest
from dealbot import market, sources
from dealbot.app import App
from dealbot.store import Store

RSS = """<?xml version="1.0" encoding="UTF-8"?><rss><channel>
<item><title>[쿠팡] 삼성 갤럭시 버즈3 프로 (150,000원/무료)</title><link>http://x/1</link></item>
<item><title>[11번가] 삼성 갤럭시 워치7 (300,000원/무료) [12]</title><link>http://x/2</link></item>
<item><title>[G마켓] 신라면 40봉 (25,000원/무료)</title><link>http://x/3</link></item>
</channel></rss>""".encode()


class FakeTG:
    chat_id = "1"
    def __init__(self): self.sent, self.queue = [], []
    def send(self, t, links=None):
        self.links = links
        self.sent.append(t)
        return len(self.sent)
    def edit(self, mid, t, links=None):
        self.sent[mid - 1] = t
        return True
    def set_commands(self, c): self.commands = c
    def updates(self, offset=0, wait=0): return [u for u in self.queue if u["update_id"] >= offset]


def items(*prices, title="삼성 갤럭시 버즈3 프로"):
    return [{"title": title, "price": p, "mall": "몰", "link": "http://n"} for p in prices]


def make(search, tmp_path):
    cfg = {"categories": {"전자제품": ["갤럭시"]}, "sources": [{"name": "뽐뿌", "url": "u"}],
           "discount_threshold": 0.15, "request_delay_seconds": 0, "min_price": 5000}
    tg = FakeTG()
    return App(cfg, Store(str(tmp_path / "t.db")), tg, search_fn=search,
               fetch_fn=lambda s: sources.parse_rss(RSS, s["name"])), tg


@pytest.mark.parametrize("t,exp", [("189,000원", 189000), ("18.9만원", 189000), ("3만5000원", 35000), ("무료", 0), ("롤케이크 400g(11,900/무배)", 11900)])
def test_parse_price(t, exp):
    assert sources.parse_price(t) == exp


def test_parse_title():
    assert sources.parse_title("[쿠팡] 갤럭시 버즈3 (150,000원/무료) [3]") == ("쿠팡", "갤럭시 버즈3", 150000)


def test_real_danawa_pages():
    import pathlib
    d = pathlib.Path(__file__).parent / "fixtures"
    new = market.relevant(market.parse_danawa((d / "danawa_new.html").read_text("utf-8")), "갤럭시 버즈3 프로")
    assert (new[0]["price"], new[0]["overseas"], "SM-R630N" in new[0]["title"]) == (219530, 170465, True)
    q = market.clean_query("삼성 갤럭시 버즈4 프로 SM-R640 블루투스 무선 이어폰 (당일항공발송 관부가세포함)")
    old = market.relevant(market.parse_danawa((d / "danawa_old.html").read_text("utf-8")), q)
    assert (old[0]["price"], old[0]["overseas"]) == (309860, 209200) and "SM-R640" in old[0]["title"]


DANAWA = """<ul><li class="prod_item prod_layer" id="productItem1">
<p class="prod_name"><a href="https://prod.danawa.com/info/?pcode=1">삼성전자 갤럭시 버즈3 프로 SM-R630N</a></p>
<div class="prod_pricelist"><ul><li><p class="price_sect"><a><strong>217,980</strong>원</a></p></li></ul></div></li>
<li class="prod_item" id="adPointItem"><p class="prod_name"><a href="x">광고 상품</a></p><p class="price_sect"><strong>1,000</strong></p></li>
<li class="prod_item" id="productItem2"><p class="prod_name"><a href="y">삼성전자 갤럭시 버즈3 프로 이어버드 단품</a></p>
<p class="price_sect"><span>중고</span><strong>59,900</strong></p></li></ul>"""


def test_parse_danawa_and_filter():
    its = market.parse_danawa(DANAWA)
    assert [i["price"] for i in its] == [217980]   # 광고 제외, 중고 가격 제외
    its2 = [{"title": "삼성전자 갤럭시 버즈3 프로 이어버드 단품", "price": 59900, "mall": "", "link": ""}]
    assert market.relevant(its2, "갤럭시 버즈3 프로") == []


def test_relevant_filters_unrelated():
    its = items(1, title="갤럭시 버즈3 프로") + items(1, title="아이폰 케이스")
    assert len(market.relevant(its, "삼성 갤럭시 버즈3 프로")) == 1


def test_boards_alert_only_when_cheap_and_in_category(tmp_path):
    def search(q):
        return items(200000, 210000, 190000, title=q) if "버즈" in q else items(310000, 300000, 305000, title=q)
    app, tg = make(search, tmp_path)
    assert app.check_boards() == 1          # 버즈만: 25% 저렴. 워치는 2%, 라면은 카테고리 밖
    assert "25%" in tg.sent[0] and "버즈3" in tg.sent[0]
    assert app.check_boards() == 0          # 같은 글은 다시 알리지 않음


def test_watchlist_uses_history_and_dedupes(tmp_path):
    price = {"low": 100000}
    app, tg = make(lambda q: items(price["low"], title=q), tmp_path)
    app.store.watch_add("갤럭시 버즈3 프로")
    app.pin("갤럭시 버즈3 프로", items(100000, title="갤럭시 버즈3 프로")[0])
    key = "watch:갤럭시 버즈3 프로"
    app.store.clear_prices(key)
    app.store.add_price(key, 100000, time.time() - 5 * 86400)
    assert app.check_watchlist() == 0       # 평소 가격
    price["low"] = 80000
    assert app.check_watchlist() == 1 and "최근 30일" in tg.sent[0]
    assert app.check_watchlist() == 0       # 같은 가격으로는 재알림 없음


def test_price_command_and_fail_notice(tmp_path):
    app, tg = make(lambda q: items(200000, title=q), tmp_path)
    tg.queue = [{"update_id": 1, "message": {"chat": {"id": 1}, "text": "/price 갤럭시 버즈3 프로"}}]
    app.handle_commands()
    assert "200,000원" in tg.sent[0]
    tg.queue = [{"update_id": 2, "message": {"chat": {"id": 1}, "text": "/status"}}]
    app.handle_commands()
    assert "마지막 특가 확인" in tg.sent[-1]
    def boom(q): raise RuntimeError("blocked")
    app2, tg2 = make(boom, tmp_path / "..")
    app2.store.watch_add("갤럭시 버즈3 프로")
    app2.run_once(); app2.run_once()
    assert sum("실패" in t for t in tg2.sent) == 1


def test_commands(tmp_path):
    app, tg = make(lambda q: [], tmp_path)
    tg.queue = [{"update_id": 5, "message": {"chat": {"id": 1}, "text": "/add 아이패드 에어 M3"}},
                {"update_id": 6, "message": {"chat": {"id": 999}, "text": "/add 남의것"}},
                {"update_id": 7, "message": {"chat": {"id": 1}, "text": "/check"}}]
    assert app.handle_commands() is True
    assert [r[0] for r in app.store.watch_list()] == ["아이패드 에어 M3"]
    assert app.handle_commands() is False   # offset 이 저장되어 다시 처리하지 않음


def test_real_feed_quirks():
    xml = """<?xml version="1.0" encoding="UTF-8" ?><rss><channel><item>
<title>[롯데온] 갤럭시 탭&amp;amp;커버 (9,490/무배)</title><link>http://x/9</link>
<description>a&nbsp;b &copy; c</description></item></channel></rss>""".encode()
    d = sources.parse_rss(xml, "뽐뿌")[0]
    assert (d.mall, d.name, d.price) == ("롯데온", "갤럭시 탭&커버", 9490)


def test_serve_loop_saves_and_stops(tmp_path):
    app, tg = make(lambda q: [], tmp_path)
    saves = []
    app.serve(hours=0.0001, save=lambda: saves.append(1), save_every=0)
    assert saves  # 끝날 때 반드시 저장


def test_category_commands(tmp_path):
    app, tg = make(lambda q: [], tmp_path)
    tg.queue = [{"update_id": i, "message": {"chat": {"id": 1}, "text": t}} for i, t in
                enumerate(["/catadd 생활용품 세제", "/catdel 전자제품 갤럭시", "/category"])]
    app.handle_commands()
    assert app.categories() == {"생활용품": ["세제"]}   # 전자제품은 키워드가 비어 삭제됨
    assert "[생활용품]" in tg.sent[-1]


def test_new_sources_and_enuri():
    import pathlib
    d = pathlib.Path(__file__).parent / "fixtures"
    cl = sources.parse_clien((d / "clien.html").read_text("utf-8"))
    assert len(cl) > 20 and cl[0].link.startswith("https://www.clien.net/service/board/jirum/")
    assert any("네이버 멤버쉽" in x.title for x in cl)
    eo = sources.parse_rss((d / "eomisae.xml").read_bytes(), "어미새")
    assert eo and eo[0].price == 43070
    en = market.parse_enuri((d / "enuri_m.html").read_text("utf-8"))
    assert en[0]["price"] == 217990 and all("중고" not in i["title"] for i in en)
    ex = market.relevant(market.parse_enuri((d / "enuri_pc.html").read_text("utf-8")), "현대 엑스티어")
    assert ex and "엑스티어" in ex[0]["title"]


def test_lookup_picks_cheapest_site(tmp_path):
    def search(q):
        return [{"title": q, "price": 220000, "overseas": 170000, "mall": "다나와", "link": "d"},
                {"title": q, "price": 217990, "overseas": 0, "mall": "에누리", "link": "e"}]
    app, tg = make(search, tmp_path)
    items = app.lookup("갤럭시 버즈3 프로")
    assert items[0]["mall"] == "에누리"
    rep = app.price_report("갤럭시 버즈3 프로")
    assert rep.index("[에누리]") < rep.index("[다나와]") and "해외구매 170,000원" in rep


@pytest.mark.parametrize("t,exp", [
    ("오즈랜드 두부과자 40g 12봉", {"g": 480, "ea": 12}),
    ("다향 훈제오리슬라이스 200g x 10", {"g": 2000, "ea": 10}),
    ("국내산 깻잎김치 500g", {"g": 500}),
    ("깨끗한나라 3겹 30m 30롤", {"m": 900, "ea": 30}),
    ("오리온 초코파이 96P 1872g(2박스)", {"g": 1872, "ea": 96}),
    ("코카콜라 제로 355ml 24캔", {"ml": 8520, "ea": 24}),
    ("엑스티어 알파 1.5L", {"ml": 1500}),
    ("TEAMGROUP DDR5 32GB (16GBx2)", {"ea": 2}),
    ("갤럭시 버즈3 프로 SM-R630N", {}),
    ("아이패드 프로11 m4 256GB", {}),
    ("네이버 멤버십 3개월 무료", {}),
])
def test_quantity(t, exp):
    assert market.quantity(t) == exp


def test_qty_ratio():
    assert market.qty_ratio("두부과자 40g 12봉", "두부과자 40g 5봉") == 2.4
    assert market.qty_ratio("깻잎김치 500g", "깻잎김치 1kg") == 0.5
    assert market.qty_ratio("갤럭시 버즈3 프로", "갤럭시 버즈3 프로 SM-R630N") is None


def test_boards_quantity_and_unmatched(tmp_path):
    rss = """<rss><channel>
<item><title>[G마켓] 두부과자 40g 12봉 (9,900원/무료)</title><link>http://x/a</link></item>
<item><title>[카톡선물하기] 갤럭시 기프티콘 이벤트 (1,360원/무료)</title><link>http://x/b</link></item>
</channel></rss>""".encode()
    def search(q):
        if "두부" in q:
            return [{"title": "두부과자 40g 5봉", "price": 6000, "overseas": 0, "mall": "다나와", "link": "d"}]
        return []
    cfg = {"categories": {"식품": ["과자"], "전자": ["갤럭시"]}, "sources": [{"name": "뽐뿌", "url": "u"}],
           "discount_threshold": 0.15, "request_delay_seconds": 0}
    tg = FakeTG()
    app = App(cfg, Store(str(tmp_path / "q.db")), tg, search_fn=search,
              fetch_fn=lambda s: sources.parse_rss(rss, s["name"]))
    assert app.check_boards() == 1                       # 시세 비교 불가 글은 바로 안 보냄
    # 5봉 6,000원 -> 12봉 환산 14,400원, 9,900원은 31% 저렴
    assert "31% 저렴" in tg.sent[0] and "14,400원" in tg.sent[0] and "2.4배" in tg.sent[0]
    assert [p["name"] for p in app._pending()] == ["갤럭시 기프티콘 이벤트"]


def test_popular_real_pages(tmp_path):
    import pathlib
    d = pathlib.Path(__file__).parent / "fixtures"
    ru = sources.parse_ruliweb((d / "ruliweb_list.html").read_text("utf-8"))
    best = [x for x in ru if "멤버십 3개월" in x.title][0]
    assert (best.votes, best.comments) == (39, 23) and best.link.endswith("/read/108246")
    cl = sources.parse_clien((d / "clien.html").read_text("utf-8"))
    assert any(x.votes > 0 for x in cl) and any(x.comments > 0 for x in cl)
    cfg = {"popular": [{"name": "루리웹", "url": "u", "type": "ruliweb", "min_votes": 20}], "request_delay_seconds": 0}
    tg = FakeTG()
    pages = {"n": ru}
    app = App(cfg, Store(str(tmp_path / "p.db")), tg, search_fn=lambda q: [], fetch_fn=lambda s: pages["n"])
    assert app.check_popular() == 0                      # 처음엔 기존 인기글로 알림 폭탄 안 보냄
    new = sources.Deal("루리웹", "루리웹:999", "[쿠팡] 새 인기 특가", "새 인기 특가", "쿠팡", 0, "http://r/999", votes=25, comments=9)
    pages["n"] = ru + [new]
    assert app.check_popular() == 1 and "추천 25" in tg.sent[0]
    assert app.check_popular() == 0


def test_watch_alltime_low_and_history(tmp_path):
    price = {"v": 100000}
    app, tg = make(lambda q: items(price["v"], title=q), tmp_path)
    app.store.watch_add("갤럭시 버즈3 프로")
    app.pin("갤럭시 버즈3 프로", items(100000, title="갤럭시 버즈3 프로")[0])
    key = "watch:갤럭시 버즈3 프로"
    app.store.clear_prices(key)
    for i, p in enumerate([100000, 99000, 98000]):
        app.store.add_price(key, p, time.time() - (3 - i) * 86400)
    price["v"] = 96000                                    # 이전 최저 98,000원보다 2% 낮음
    assert app.check_watchlist() == 1 and "등록 후 최저가 갱신" in tg.sent[0]
    assert app.check_watchlist() == 0                     # 같은 가격 재알림 없음
    rep = app.history_report("버즈3")
    assert "지금 96,000원" in rep and "등록 후 최저 96,000원" in rep and "일별 최저가" in rep

def test_ruliweb_ended_and_title_ended():
    import pathlib
    ru = sources.parse_ruliweb((pathlib.Path(__file__).parent / "fixtures" / "ruliweb_list.html").read_text("utf-8"))
    ended = [d for d in ru if d.ended]
    assert ended and len(ended) < len(ru) / 2
    assert sources.is_ended("[종료] [쿠팡] 라면 40봉") and sources.is_ended("[쿠팡] 라면 (품절)")
    assert not sources.is_ended("[쿠팡] 종료 임박 라면")


def test_dedupe_block_ended(tmp_path):
    rss = lambda title, link: f"<rss><channel><item><title>{title}</title><link>{link}</link></item></channel></rss>".encode()
    pages = {
        "뽐뿌": rss("[G마켓] 삼성 갤럭시 버즈3 프로 (150,000원/무료)", "http://p/1"),
        "루리웹": rss("[지마켓] 갤럭시 버즈3 프로 150,000원", "http://r/1")
                 .replace(b"</channel>", rss("[쿠팡] 갤럭시 탭 렌탈 (9,900원)", "http://r/2")[14:-16] + b"</channel>"),
        "클리앙": rss("[종료] [쿠팡] 갤럭시 워치 (99,000원)", "http://c/1"),
    }
    cfg = {"categories": {"전자": ["갤럭시"]}, "request_delay_seconds": 0, "discount_threshold": 0.15,
           "sources": [{"name": n, "url": "u"} for n in pages]}
    tg = FakeTG()
    app = App(cfg, Store(str(tmp_path / "d.db")), tg,
              search_fn=lambda q: items(200000, 210000, title=q) if "버즈" in q else [],
              fetch_fn=lambda s: sources.parse_rss(pages[s["name"]], s["name"]))
    tg.queue = [{"update_id": 1, "message": {"chat": {"id": 1}, "text": "/block 렌탈"}}]
    app.handle_commands()
    assert app.check_boards() == 1                     # 버즈3 1건만 (중복·렌탈·종료 제외)
    alert = [t for t in tg.sent if "버즈3" in t]
    assert len(alert) == 1 and "같은 특가: 루리웹" in alert[0]


def test_add_shows_current_price_and_menu(tmp_path):
    app, tg = make(lambda q: items(217990, title="삼성전자 " + q + " SM-R630N"), tmp_path)
    tg.queue = [{"update_id": 1, "message": {"chat": {"id": 1}, "text": "/add 갤럭시 버즈3 프로"}}]
    app.handle_commands()
    assert "현재 최저가 217,990원" in tg.sent[0]
    assert len(app.store.price_series("watch:갤럭시 버즈3 프로")) == 1
    app.serve(hours=0.00001)
    assert ("block", "제외 키워드 추가 (예: /block 렌탈)") in tg.commands



@pytest.mark.parametrize("t,exp", [
    ("[지마켓] 파이어엠블렘 만자천홍 98000+배송무료", 98000),
    ("[쿠팡] 라면 40봉 12,900/무배", 12900),
    ("[11번가] 생수 2L 24병 15900 무료배송", 15900),
    ("[Amazon.jp] DDR5 32GB (jpy 64980 / 무배,직배)", 0),
    ("[이베이] 노트북 (600$/배대지)", 0),
    ("DDR5 6000MHz 32GB", 0),
])
def test_price_without_won(t, exp):
    assert sources.parse_price(t) == exp


def test_dedupe_cheaper_realerts(tmp_path):
    app, tg = make(lambda q: [], tmp_path)
    assert app.notify("A", "삼성 갤럭시 버즈3 프로", 150000, "뽐뿌")
    assert not app.notify("B", "갤럭시 버즈3 프로", 152000, "루리웹")   # 3% 이내 비쌈 -> 묶음
    assert app.notify("C", "갤럭시 버즈3 프로", 149000, "클리앙")       # 더 쌈 -> 새 알림
    assert not app.notify("D", "갤럭시 버즈3 프로", 149000, "뽐뿌")     # 새 최저와 같음 -> 묶음
    assert tg.sent[0].startswith("A") and "같은 특가: 루리웹" in tg.sent[0] and tg.sent[1].startswith("C")


def test_change_only_records_and_compact(tmp_path):
    import sqlite3
    path = str(tmp_path / "c.db")
    st = Store(path)
    for i, p in enumerate([100, 100, 100, 90, 90, 100]):   # 예전 방식으로 쌓인 기록 흉내
        st.db.execute("INSERT INTO prices VALUES(?,?,?)", ("k", p, 1000 + i))
    st.db.commit()
    st2 = Store(path)                                       # 다시 열면 정리
    assert [p for _, p in st2.price_series("k")] == [100, 90, 100]
    assert st2.add_price("k", 100) is False and st2.add_price("k", 95) is True


def test_time_weighted_median(tmp_path):
    st = Store(str(tmp_path / "m.db"))
    now = time.time()
    st.add_price("k", 100000, now - 10 * 86400)   # 9일 동안 100,000
    st.add_price("k", 50000, now - 1 * 86400)     # 하루 동안 50,000
    assert st.history_median("k") == 100000        # 기록 개수가 아니라 유지된 시간 기준


def test_stall_notice(tmp_path):
    app, tg = make(lambda q: [], tmp_path)
    app.store.set_meta("heartbeat", time.time() - 3 * 3600)
    app.serve(hours=0.00001)
    assert "180분 동안 멈춰" in tg.sent[0]
    tg.sent.clear()
    app.serve(hours=0.00001)                       # 바로 다시 시작하면 알림 없음
    assert not any("멈춰" in t for t in tg.sent)


def test_shops_without_keys_are_silent(monkeypatch):
    from dealbot import shops
    for k in ("COUPANG_ACCESS_KEY", "COUPANG_SECRET_KEY", "ALI_APP_KEY", "ALI_APP_SECRET"):
        monkeypatch.delenv(k, raising=False)
    assert shops.coupang_goldbox() == [] and shops.ali_hot() == []
    assert sources.fetch_source({"name": "쿠팡 골드박스", "type": "coupang_goldbox"}) == []


def test_coupang_sign_and_parse(monkeypatch):
    from dealbot import shops
    auth = shops.coupang_auth("GET", "/v2/x", "a=1", "AK", "SK", now=0)
    assert auth.startswith("CEA algorithm=HmacSHA256, access-key=AK, signed-date=700101T000000Z, signature=")
    import hmac, hashlib
    assert auth.endswith(hmac.new(b"SK", b"700101T000000ZGET/v2/xa=1", hashlib.sha256).hexdigest())
    monkeypatch.setenv("COUPANG_ACCESS_KEY", "AK"); monkeypatch.setenv("COUPANG_SECRET_KEY", "SK")
    class R:
        def raise_for_status(self): pass
        def json(self): return {"rCode": "0", "data": [
            {"productId": 7, "productName": "농심 신라면 40봉", "productPrice": 25900, "productUrl": "https://link.coupang.com/a", "isRocket": True}]}
    seen = {}
    monkeypatch.setattr(shops.requests, "get", lambda url, headers, timeout: seen.update(url=url, h=headers) or R())
    d = shops.coupang_goldbox()[0]
    assert (d.source, d.price, d.mall, d.link) == ("쿠팡 골드박스", 25900, "쿠팡", "https://link.coupang.com/a")
    assert "로켓배송" in d.title and seen["url"].endswith("/products/goldbox")


def test_ali_sign_and_parse(monkeypatch):
    from dealbot import shops
    import hmac, hashlib
    assert shops.ali_sign({"b": "2", "a": "1"}, "S") == hmac.new(b"S", b"a1b2", hashlib.sha256).hexdigest().upper()
    monkeypatch.setenv("ALI_APP_KEY", "K"); monkeypatch.setenv("ALI_APP_SECRET", "S")
    body = {"aliexpress_affiliate_hotproduct_query_response": {"resp_result": {"resp_code": 200, "result": {
        "products": {"product": [{"product_id": 1, "product_title": "베이스어스 무선 이어버드",
                                  "target_sale_price": "23,500", "target_original_price": "58000",
                                  "promotion_link": "https://s.click.aliexpress.com/x"}]}}}}}
    class R:
        def raise_for_status(self): pass
        def json(self): return body
    sent = {}
    monkeypatch.setattr(shops.requests, "post", lambda url, data, timeout: sent.update(data) or R())
    d = shops.ali_hot()[0]
    assert (d.price, d.mall, d.title) == (23500, "알리", "[해외] 베이스어스 무선 이어버드")
    assert sent["target_currency"] == "KRW" and sent["sign"] == shops.ali_sign(
        {k: v for k, v in sent.items() if k != "sign"}, "S")


def test_api_source_interval(tmp_path):
    calls = []
    cfg = {"categories": {}, "request_delay_seconds": 0,
           "sources": [{"name": "쿠팡 골드박스", "type": "coupang_goldbox", "interval_minutes": 60}]}
    app = App(cfg, Store(str(tmp_path / "i.db")), FakeTG(), search_fn=lambda q: [],
              fetch_fn=lambda s: calls.append(1) or [])
    app.check_boards(); app.check_boards()
    assert len(calls) == 1                       # 60분 안에는 다시 호출하지 않음



def test_watch_flipflop_products_no_repeat(tmp_path):
    """'화장지' 처럼 넓은 이름: 사이트마다 다른 상품이 번갈아 잡혀도 고정 상품만 추적, 같은 알림 반복 없음."""
    nb = {"title": "노브랜드 3겹 화장지 33m 30롤", "price": 10050, "overseas": 0, "mall": "에누리", "link": "e/88184212"}
    other = {"title": "깨끗한나라 순수 3겹 30m 30롤", "price": 22650, "overseas": 0, "mall": "다나와", "link": "d/1"}
    turn = {"n": 0}
    def search(q):
        turn["n"] += 1
        return [dict(nb)] if turn["n"] % 2 else [dict(other)]
    app, tg = make(search, tmp_path)
    app.store.watch_add("화장지")
    app.check_watchlist()                               # 예전 등록 제품 -> 고정 안내 1회
    assert len(tg.sent) == 1 and "고정했어요" in tg.sent[0] and "노브랜드" in tg.sent[0]
    for _ in range(6):
        app.check_watchlist()
    assert len(tg.sent) == 1                            # 가격 그대로 -> 추가 알림 없음
    assert [p for _, p in app.store.price_series("watch:화장지")] == [10050]


def test_pinned_pick_matches_same_product_across_sites(tmp_path):
    app, _ = make(lambda q: [], tmp_path)
    pin = {"title": "노브랜드 3겹 화장지 33m 30롤", "link": "e/1", "mall": "에누리", "price": 10050}
    its = [{"title": "노브랜드 3겹 화장지 33m 30롤", "price": 9900, "mall": "다나와", "link": "d/9"},
           {"title": "노브랜드 3겹 화장지 33m 24롤", "price": 7000, "mall": "다나와", "link": "d/8"},
           {"title": "노브랜드 3겹 화장지 33m 30롤", "price": 10050, "mall": "에누리", "link": "e/1"}]
    assert app.pinned_pick(pin, its)["price"] == 9900   # 24롤은 다른 상품



def test_category_excludes_appliances(tmp_path):
    cats = {"전자제품": ["노트북"], "식품": ["김치", "커피", "음료", "쌀"]}
    m = lambda t: sources.match_category(t, cats)
    assert m("[하이마트] 삼성 비스포크 김치냉장고 490L") == ""
    assert m("[쿠팡] 드롱기 전자동 커피머신") == ""
    assert m("[G마켓] 종가 포기김치 5kg") == "식품"
    assert m("[11번가] 맥심 커피믹스 180T") == "식품"
    app, tg = make(lambda q: [], tmp_path)
    tg.queue = [{"update_id": 1, "message": {"chat": {"id": 1}, "text": "/catex 식품 쌀국수"}}]
    app.handle_commands()
    assert sources.match_category("쌀국수 밀키트", cats, app.cat_excludes()) == ""



def test_parse_reaction_real_pages():
    import pathlib
    d = pathlib.Path(__file__).parent / "fixtures"
    ru = sources.parse_reaction((d / "ruliweb_view.html").read_text("utf-8"), "ruliweb")
    assert (ru["votes"], ru["comments"]) == (7, 40) and len(ru["texts"]) > 30
    cl = sources.parse_reaction((d / "clien_view.html").read_text("utf-8"), "clien")
    assert (cl["votes"], cl["comments"]) == (1, 41) and "순삭이네요? ㅜ" in cl["texts"]
    eo = sources.parse_reaction((d / "eomisae_view.html").read_text("utf-8"), "eomisae")
    assert eo["votes"] == 56 and eo["comments"] >= 2
    assert sources.view_kind("http://www.ppomppu.co.kr/zboard/view.php?id=ppomppu&no=1") is None


def test_ppomppu_rss_hits():
    import pathlib
    ds = sources.parse_rss((pathlib.Path(__file__).parent / "fixtures" / "ppomppu.xml").read_bytes(), "뽐뿌")
    d = [x for x in ds if "메가커피" in x.title][0]       # <hits> [1|311|1|0]
    assert (d.comments, d.votes, d.downvotes) == (1, 1, 0)


def _pending_app(tmp_path, react):
    rss = """<rss><channel><item><title>[카톡선물하기] 메가커피 아메리카노 (1,360원/무료)</title>
<link>https://bbs.ruliweb.com/market/board/1020/read/1</link></item></channel></rss>""".encode()
    cfg = {"categories": {"식품": ["커피"]}, "sources": [{"name": "루리웹", "url": "u"}],
           "request_delay_seconds": 0, "pending": {"check_minutes": 0}}
    tg = FakeTG()
    app = App(cfg, Store(str(tmp_path / "pd.db")), tg, search_fn=lambda q: [],
              fetch_fn=lambda s: sources.parse_rss(rss, s["name"]), react_fn=react)
    return app, tg


def test_pending_waits_then_sends(tmp_path):
    state = {"r": {"votes": 1, "downvotes": 0, "comments": 2, "texts": ["좋네요"]}}
    app, tg = _pending_app(tmp_path, lambda link: state["r"])
    app.check_boards()
    assert app.check_pending() == 0 and len(app._pending()) == 1     # 반응 부족 -> 대기
    state["r"] = {"votes": 6, "downvotes": 0, "comments": 4, "texts": ["샀어요", "광고같네"]}
    assert app.check_pending() == 1 and app._pending() == []
    assert "반응 확인됨" in tg.sent[0] and "추천 6" in tg.sent[0] and "바이럴 의심 댓글 1개" in tg.sent[0]


@pytest.mark.parametrize("r", [
    {"votes": 9, "downvotes": 0, "comments": 12, "texts": ["업자 광고네", "바이럴 ㅋㅋ", "ㅇㅇ"]},
    {"votes": 9, "downvotes": 0, "comments": 12, "texts": ["벌써 품절", "종료됐어요"]},
    {"votes": 3, "downvotes": 5, "comments": 12, "texts": []},
])
def test_pending_drops_bad(tmp_path, r):
    app, tg = _pending_app(tmp_path, lambda link: r)
    app.check_boards()
    assert app.check_pending() == 0 and app._pending() == [] and tg.sent == []


def test_pending_expires(tmp_path):
    app, tg = _pending_app(tmp_path, lambda link: {"votes": 0, "downvotes": 0, "comments": 0, "texts": []})
    app.check_boards()
    items = app._pending(); items[0]["ts"] -= 4 * 3600; app._save_pending(items)
    assert app.check_pending() == 0 and app._pending() == []



def test_model_suffix_is_different_product():
    its = [{"title": "로지텍 로지텍G G304rWH LIGHTSPEED 게이밍 마우스 (정품)", "price": 77890, "mall": "다나와", "link": "a"},
           {"title": "로지텍 G304 LIGHTSPEED 무선 게이밍 마우스", "price": 39000, "mall": "다나와", "link": "b"}]
    got = market.relevant(its, "로지텍 G304 게이밍마우스")
    assert [i["price"] for i in got] == [39000]
    s3 = [{"title": "삼성전자 갤럭시 버즈3 프로 SM-R630N", "price": 1, "mall": "x", "link": "c"}]
    assert market.relevant(s3, "갤럭시 버즈3 프로 SM-R630")       # 한 글자 차이는 같은 모델


@pytest.mark.parametrize("t,mall,name", [
    ("[특가] YZ 테슬라 핸드폰 홀더(17,750원)", "", "YZ 테슬라 핸드폰 홀더"),
    ("[특가] [쿠팡] 신라면 40봉 (25,000원/무료)", "쿠팡", "신라면 40봉"),
    ("G마켓) 오리온 초코파이 96P 1872g(2박스) (20,950원/무료)", "G마켓", "오리온 초코파이 96P 1872g(2박스)"),
    ("[네이버] 다향 훈제오리 200g x 10 (28,000원/무료)", "네이버", "다향 훈제오리 200g x 10"),
])
def test_mall_tags(t, mall, name):
    m, n, _ = sources.parse_title(t)
    assert (m, n) == (mall, name)


def test_source_default_mall(monkeypatch):
    rss = "<rss><channel><item><title>QCY 무선 이어폰</title><link>http://p/1</link></item></channel></rss>".encode()
    class R:
        content = rss
        def raise_for_status(self): pass
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: R())
    d = sources.fetch_source({"name": "알리뽐뿌", "url": "u", "mall": "알리"})[0]
    assert d.mall == "알리"


def _http_error(code):
    import requests
    r = requests.Response(); r.status_code = code
    return requests.HTTPError(str(code), response=r)


def _board_app(tmp_path, feed, categories=None):
    cfg = {"categories": categories or {"식품": ["라면", "우유"], "전자제품": ["이어폰", "버즈"]},
           "sources": [{"name": "뽐뿌", "url": "u"}], "request_delay_seconds": 0}
    tg = FakeTG()
    def fetch(s):
        return [sources.Deal(s["name"], i, t, *(lambda m, n, p: (n, m, p))(*sources.parse_title(t)), "http://p/" + i)
                for i, t in feed]
    return App(cfg, Store(str(tmp_path / "b.db")), tg, fetch_fn=fetch), tg


def test_blocked_sites_rest_and_notify_once(tmp_path, monkeypatch):
    calls = []
    state = {"ok": False}
    def site(q):
        calls.append(q)
        if not state["ok"]:
            raise _http_error(403)
        return items(50000, title=q)
    monkeypatch.setattr(market, "search", site); monkeypatch.setattr(market, "search_enuri", site)
    app, tg = _board_app(tmp_path, [])
    app.store.watch_add("하겐다즈 파인트")
    for _ in range(5):
        app.run_once()
    assert len(calls) == 2                                   # 사이트마다 한 번만 요청
    assert len(tg.sent) == 1 and "반복해서 보내지 않아요" in tg.sent[0]
    for site_name, _ in app.SITES:                            # 하루 뒤에도 막혀 있으면 조용히 다시 쉼
        app.store.set_meta("site_off:" + site_name, 1)
    app.run_once()
    assert len(calls) == 4 and len(tg.sent) == 1
    state["ok"] = True
    for site_name, _ in app.SITES:
        app.store.set_meta("site_off:" + site_name, 1)
    app.run_once()
    assert any("다시 돼요" in t for t in tg.sent) and not app.price_down()


def test_past_price_matching():
    f = market.past_price
    assert f("농심 신라면 120g 40개", "농심 신라면 120g 20개", 14000, True) == 28000
    assert f("농심 신라면 40봉", "농심 신라면 건면 순한맛 40봉", 1, True) is None
    assert f("농심 신라면 40봉", "농심 신라면", 1, True) is None
    assert f("삼성 갤럭시 버즈3 프로", "삼성 갤럭시 버즈4 프로", 1, False) is None
    assert f("삼성 갤럭시 버즈3 프로", "갤럭시 버즈3 프로", 150000, False) == 150000


def test_past_deal_alert_links_and_watch(tmp_path, monkeypatch):
    def blocked(q): raise _http_error(403)
    monkeypatch.setattr(market, "search", blocked); monkeypatch.setattr(market, "search_enuri", blocked)
    feed = [("1", "[쿠팡] 농심 신라면 40봉 (28,000원/무료)")]
    app, tg = _board_app(tmp_path, feed)
    app.check_boards()
    assert app._pending() and app.store.deal_count() == 1     # 첫 글: 비교할 기록 없음 -> 반응 대기
    feed.append(("2", "[G마켓] 농심 신라면 40봉 (22,400원/무료)"))
    assert app.check_boards() == 1
    assert "지난 핫딜보다 20% 저렴" in tg.sent[-1] and "28,000원" in tg.sent[-1]
    assert [t for t, _ in tg.links] == ["다나와 시세", "네이버 쇼핑"]
    feed.append(("3", "[11번가] 농심 신라면 40봉 (30,800원/무료)"))
    assert app.check_boards() == 0 and "비쌈" in app._pending()[-1]["note"]
    app.store.watch_add("하겐다즈 파인트")
    feed.append(("4", "[컬리] 하겐다즈 바닐라 파인트 473ml 4개 (27,000원/무료)"))
    assert app.check_boards() == 1 and "'하겐다즈 파인트' 핫딜이 올라왔어요" in tg.sent[-1]
    assert "22,400원" in app.price_report("신라면")
    assert "막힘" in app.status_report()


def test_dead_board_rests(tmp_path):
    calls = []
    app, _ = _board_app(tmp_path, [])
    def dead(s): calls.append(1); raise OSError("timeout")
    app.fetch = dead
    app.check_boards(); app.check_boards()
    assert len(calls) == 1 and "연결 안 되는 게시판: 뽐뿌" in app.status_report()


def test_price_in_name_is_ignored():
    assert market.clean_query("쟌슨빌 부대찌개 500g 3팩 13,150원") == "쟌슨빌 부대찌개 500g 3팩"
    assert market.past_price("쟌슨빌 부대찌개 500g 3팩 12,000원", "쟌슨빌 부대찌개 500g 3팩 13,150원", 13150, True) == 13150
