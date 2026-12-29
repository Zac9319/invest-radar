import json, math, sys, urllib.request, datetime
# 08:10 進場機會分析用：停損＝進場價−1.5×ATR14（天天研究⑥⑨⑳），每筆風險 1%，槓桿上限 3 倍
# 50 日均線 + 波動度倉位 + 平均K，逐行對照 App 的 ma50Run()
import os
MA, VOL, MAXW, BAND, FEE, TV = 50, 30, 1.0, 0.10, 0.001, 0.40
EQ = float(os.environ.get('EQUITY', '1000')); RISK = 0.01; MAXLEV = 3

def run(o, h, l, c):
    haOp = haCp = None; inT = False; coin = 0.0; cash = 1.0; s = 0.0; lr = []; out = []
    for i in range(len(c)):
        haC = (o[i] + h[i] + l[i] + c[i]) / 4
        haO = (o[i] + c[i]) / 2 if haOp is None else (haOp + haCp) / 2
        haUp = haC > haO; haOp, haCp = haO, haC
        s += c[i]
        if i >= MA: s -= c[i - MA]
        ma = s / MA if i >= MA - 1 else None
        if i > 0: lr.append(math.log(c[i] / c[i - 1]))
        vol = None
        if len(lr) >= VOL:
            w = lr[-VOL:]; m = sum(w) / len(w)
            vol = math.sqrt(sum((x - m) ** 2 for x in w) / (len(w) - 1)) * math.sqrt(365)
        up = ma is not None and c[i] > ma
        if not inT and up and haUp: inT = True
        elif inT and not up: inT = False
        tgt = (min(MAXW, TV / vol) if vol else MAXW) if inT else 0.0
        if coin: coin *= c[i] / c[i - 1]
        eqv = coin + cash; cur = coin / eqv if eqv else 0
        enter = tgt > 0 and coin == 0; exitAll = tgt == 0 and coin != 0
        adj = not enter and not exitAll and coin != 0 and tgt > 0 and abs(tgt - cur) > BAND
        if enter or exitAll or adj:
            d = -coin if exitAll else tgt * eqv - coin
            cash -= d + FEE * abs(d); coin = 0.0 if exitAll else coin + d
        tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) if i else h[i] - l[i]
        out.append(dict(c=c[i], ma=ma, vol=vol, tr=tr, enter=enter, exit=exitAll, adj=adj, add=adj and tgt > cur, tgt=tgt, inT=inT))
    return out

def plan(x, rs):
    r = rs[-1]; atr = sum(z['tr'] for z in rs[-14:]) / 14
    entry = r['c']; stop = entry - 1.5 * atr
    dist = (entry - stop) / entry
    if dist <= 0: return '停損距離異常，跳過'
    risk_notional = EQ * RISK / dist
    notional = min(risk_notional, EQ * MAXLEV)
    ch20 = (entry / x['c'][-21] - 1) * 100 if len(x['c']) > 21 else float('nan')
    return (f"進場約 {entry:.6g}｜停損 {stop:.6g}（進場價 − 1.5×ATR14 硬停損，距離 {dist*100:.1f}%；收盤跌破 SMA50 {r['ma']:.6g} 也全賣）｜"
            f"建議部位 {notional:,.0f} 美金（約 {notional/EQ:.1f} 倍槓桿，觸停損約虧 {notional*dist:,.0f} 美金＝帳戶 {notional*dist/EQ*100:.1f}%）｜"
            f"策略目標倉位 {r['tgt']*100:.0f}%｜年化波動 {(r['vol'] or 0)*100:.0f}%｜20 日漲跌 {ch20:+.1f}%｜高於 SMA50 {(entry/r['ma']-1)*100:+.1f}%")

# 拆股／配股守門（和 App 的 splitFix()、caCheck() 同一套，皮皮 12-25 第 8 輪；天天 12-25 第 8 輪建議，為 META 配 C 股先準備；天天㉖：訴訟期間暫停，最快 2027-04 審判後）
#  ・單日收盤與開盤都剛好約 1/2、1/3…或 2、3 倍（誤差 12% 內）→ 視為資料源沒調整的拆股，把之前的 K 乘回同比例再算
#  ・其餘單日收盤跌超過 40%（或漲超過 67%）→ 疑似配股或資料錯誤：最新一根是這種 K 就不出買賣訊號、改印「人工確認」
#  ・r11（天天 12-25 第 9 輪㉓）：split_fix 在「最新一根」還原的也一樣人工確認、不出訊號（12% 容許誤差可能把 0.55 倍或真腰斬當成 1 拆 2）
#    split_fix 把還原紀錄放在回傳 dict 的 '_fx'，ca_check 看到最新一根在裡面就回傳拆股比例；signals_log.py 只呼叫這兩個函式，所以自動一致
SPLIT_K = [1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10, 1 / 20, 2, 3, 4, 5, 10]
CA_JUMP = 0.6

def split_fix(x):
    o, h, l, c = (list(x[k]) for k in ('o', 'h', 'l', 'c')); fx = []
    for i in range(len(c) - 1, 0, -1):
        p = c[i - 1]
        if not p > 0 or not c[i] > 0: continue
        rc, ro = c[i] / p, o[i] / p
        if abs(math.log(rc)) < 0.5: continue
        k = next((k for k in SPLIT_K if abs(rc / k - 1) < 0.12 and abs(ro / k - 1) < 0.12), None)
        if k is None: continue
        for j in range(i): o[j] *= k; h[j] *= k; l[j] *= k; c[j] *= k
        fx.append((x['t'][i], k))
    return dict(x, o=o, h=h, l=l, c=c, _fx=fx), fx

def ca_check(x):  # split_fix 之後呼叫；回傳最新一根的比例（疑似才回傳）與 50 根內較舊的疑似日
    c = x['c']; last = None; old = []
    if c and any(t == x['t'][-1] for t, _ in x.get('_fx', [])): last = next(k for t, k in x['_fx'] if t == x['t'][-1])
    for i in range(max(1, len(c) - MA), len(c)):
        if not c[i - 1] > 0 or not c[i] > 0: continue
        r = c[i] / c[i - 1]
        if r <= CA_JUMP or r >= 1 / CA_JUMP:
            if i == len(c) - 1: last = last or r
            else: old.append((x['t'][i], r))
    return last, old

def day_of(t): return datetime.date(1970, 1, 1) + datetime.timedelta(days=t)

# 下一根的出場價（皮皮 12-25 第 12 輪，和 App 的 nextExitPx() 同一套）：出場條件是「收盤 ≤ 當天 SMA50」，
# 下一根的 SMA50＝(最近 49 根收盤＋下一根收盤)÷50 → 化簡成「下一根收盤 ≤ 最近 49 根收盤平均」。今天就能算出確定的價位，可先設價格提醒
def exit_px(c): return sum(c[-(MA - 1):]) / (MA - 1) if len(c) >= MA - 1 else None

# NYSE 休市（closed）與提早收盤（early），美東日期；和 App（皮皮待審 index.html 的 NYSE_DAYS）同一份
NYSE_DAYS = {'2026-12-24': 'early', '2026-12-25': 'closed', '2027-01-01': 'closed', '2027-01-18': 'closed', '2027-02-15': 'closed',
             '2027-03-26': 'closed', '2027-05-31': 'closed', '2027-06-18': 'closed', '2027-07-05': 'closed', '2027-09-06': 'closed',
             '2027-11-25': 'closed', '2027-11-26': 'early', '2027-12-24': 'closed'}
US_MAXLAG = 2   # 美股落後超過 2 個交易日不出訊號（和 App MA50_MAXLAG 一致；原本是 5 個日曆天）
CRYPTO_MAXLAG = 2  # 加密應有昨天（UTC）的 K，落後超過 2 天不出訊號（等同原本「距今超過 3 天」）
EARN_PRE = 10   # 交易規則第 5 條：美股財報反應日前 10 個交易日不新進場（只看 earnings.json 官方確認的日期）

def is_trade_day(d):
    return d.weekday() < 5 and NYSE_DAYS.get(d.isoformat()) != 'closed'

def step_trade_day(d, k=1):
    d += datetime.timedelta(days=k)
    while not is_trade_day(d): d += datetime.timedelta(days=k)
    return d

def trade_days_between(a, b):  # a 之後到 b（含 b）有幾個交易日
    n = 0
    while a < b and n < 400:
        a += datetime.timedelta(days=1)
        if is_trade_day(a): n += 1
    return n

def ny_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo('America/New_York'))
    except Exception:  # 沒有時區資料時用 −5 小時近似
        return datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)

def us_want(now=None):  # 應該要有哪一天的美股收盤：美東 22:00 後要有當天，否則前一個交易日（同 App usBehind）
    now = now or ny_now(); td = now.date()
    return td if is_trade_day(td) and now.hour >= 22 else step_trade_day(td, -1)

# 皮皮 12-29〔57〕：已收盤的最近一個美股交易日（美東 16:00、提早收盤日 13:00 後就算當天，不加 us_want() 的 6 小時寬限）。
# 只拿來提醒「美股最新收盤還沒進」，不影響停更門檻與訊號（那些仍用 us_want()）
def us_closed(now=None):
    now = now or ny_now(); td = now.date()
    close_h = 13 if NYSE_DAYS.get(td.isoformat()) == 'early' else 16
    return td if is_trade_day(td) and now.hour >= close_h else step_trade_day(td, -1)

def load_earnings():
    # earnings.json：皮皮維護、放在 main 根目錄（使用者點頭上線後才有）。EARNINGS_FILE 可指定本機檔案測試
    try:
        if os.environ.get('EARNINGS_FILE'):
            j = json.load(open(os.environ['EARNINGS_FILE'], encoding='utf-8'))
        else:
            j = json.load(urllib.request.urlopen(base + 'main/earnings.json', timeout=30))
        return {x['sym']: x for x in j.get('list', []) if x.get('sym') and x.get('date')}, j.get('updated', '?')
    except Exception as e:
        return None, str(e)

def earn_info(e, today):
    d = datetime.date.fromisoformat(e['date'])
    react = step_trade_day(d) if e.get('time') == 'amc' else d  # 盤後公布 → 下一個交易日才反應
    if react < today: return None
    return react, trade_days_between(today, react)

def check(url, label, kind, earn=None):
    # K 線停更守門（天天㉓／皮皮⑩：XMR 停在 2024-02-20 仍被當新資料）＋舊訊號標示（皮皮 12-23 ⑤：資料沒更新時 08:10 會重複推昨天的訊號）
    utc_today = datetime.datetime.now(datetime.timezone.utc).date()
    want = us_want() if kind == 'us' else utc_today - datetime.timedelta(days=1)
    ny_today = ny_now().date()
    closed = us_closed() if kind == 'us' else None  # 〔57〕
    edge = []  # 〔57〕美股最新收盤還沒進時：持有中、收盤離下一根出場價不到 3% 的檔
    try:
        d = json.load(urllib.request.urlopen(url, timeout=30))
    except Exception as e:
        print(f"[{label}] 讀不到資料：{e}"); return
    upd = d.get('updated', '?'); hits = []; skipped = []; late = []; earn_exit = []; manual = []; quiet = []; newest = None
    near = []  # 天天 12-25 ㉚：持有中、離 50 日線不到 1 個 ATR14 的檔（和 App 的 atrDist()／exitNearHtml() 同一套）
    for x in d.get('list', []):
        if len(x.get('c', [])) < 80: continue
        fx, ca, ca_old = [], None, []
        if kind == 'us':
            x, fx = split_fix(x); ca, ca_old = ca_check(x)
        rs = run(x['o'], x['h'], x['l'], x['c']); r = rs[-1]
        day = datetime.date(1970, 1, 1) + datetime.timedelta(days=x['t'][-1])
        lag = (trade_days_between(day, want) if kind == 'us' else (want - day).days) if day < want else 0
        if lag > (US_MAXLAG if kind == 'us' else CRYPTO_MAXLAG):
            skipped.append(f"{x['sym']}（{day}）"); continue
        newest = max(newest or day, day)
        if lag: late.append(x['sym'])
        E = earn_info(earn[x['sym']], ny_today) if earn and x['sym'] in earn else None
        if E and kind == 'us' and r['inT'] and not r['enter'] and not r['exit'] and E[1] <= 1:
            e = earn[x['sym']]
            earn_exit.append(f"{x['sym']} 財報 {e['date']}{'盤後' if e.get('time') == 'amc' else '盤前' if e.get('time') == 'bmo' else ''}"
                             f"{'' if e.get('confirmed') else '（預估、未確認）'}，反應日 {E[0]}：持有的話，第 5 條要在反應日前一天收盤出場")
        tag = '買進' if r['enter'] else '全部賣出' if r['exit'] else ('加碼' if r['add'] else '減碼') if r['adj'] else None
        if ca is not None:
            if any(t == x['t'][-1] for t, _ in fx):
                manual.append(f"{x['sym']}（K棒日 {day}，疑似 {'1 拆 %d' % round(1 / ca) if ca < 1 else '%d 併 1' % round(ca)} 未調整、已自動還原；比例可能不準或真的腰斬{'；還原後系統會說「' + tag + '」' if tag else ''}）"); continue
            manual.append(f"{x['sym']}（K棒日 {day}，單日{'跌' if ca < 1 else '漲'} {abs(ca - 1) * 100:.0f}%，比例對不上一般拆股{'；照原始資料系統會說「' + tag + '」' if tag else ''}）"); continue
        unit = '個交易日' if kind == 'us' else '天'
        note = ''.join(f"\n    ⚠ {day_of(t)} 疑似 {'1 拆 %d' % round(1 / k) if k < 1 else '%d 併 1' % round(k)} 未調整，已自動還原計算，請到 TradingView 確認" for t, k in fx if (day - day_of(t)).days <= 90)
        note += ''.join(f"\n    ⚠ {day_of(t)} 單日{'跌' if q < 1 else '漲'} {abs(q - 1) * 100:.0f}%（比例對不上拆股），SMA50 含這根，先查新聞確認" for t, q in ca_old)
        if r['inT'] and not r['exit']:  # 持有中（含今天剛買進）；ATR14＝最近 14 根真實波幅簡單平均，同 plan()
            atr = sum(z['tr'] for z in rs[-14:]) / 14
            if atr > 0 and (r['c'] - r['ma']) / atr < 1: near.append((round((r['c'] - r['ma']) / atr, 2), x['sym'], exit_px(x['c'])))
            ep = exit_px(x['c'])
            if closed and day < closed and ep and r['c'] / ep - 1 < 0.03: edge.append(f"{x['sym']} 收盤 ≤ {ep:.6g} 就出（{day.month}/{day.day} 收 {r['c']:.6g}，差 {(r['c'] / ep - 1) * 100:.1f}%）")
        if not tag:
            if note: quiet.append(f"{x['sym']}：" + note.replace('\n    ⚠ ', ' ⚠ ').strip())
            continue
        line = f"{tag} {x['sym']}（K棒日 {day}{'，舊資料' if x.get('stale') else ''}{('，落後 %d %s' % (lag, unit)) if lag else ''}{'，待確認：%d/%d 收盤還沒進' % (closed.month, closed.day) if tag == '買進' and closed and day < closed else ''}）"
        line += note  # 拆股自動還原、50 根內有對不上比例的大跳動：先提醒
        # 三叔 12-29 依天天 (133)：「加碼／減碼」是原本 50 日均線＋波動度倉位策略的調倉（目標倉位＝40% ÷ 30 天年化波動），
        # 不是金字塔加碼（12-25 結案不採用）。實戰帳戶照交易規則只在「買進」進場、每檔一筆 1% 風險，調倉不動作；
        # 以前加碼行也附一整份 1% 試算，照做同一檔風險會變約 2%，所以只有「買進」附 plan()，調倉行改寫明「實戰不動作」
        if tag == '買進':
            e = earn.get(x['sym']) if earn else None
            if E and E[1] <= EARN_PRE and e.get('confirmed'):
                line += (f"\n    ⛔ 交易規則第 5 條擋下：財報 {e['date']}{'盤後' if e.get('time') == 'amc' else '盤前'}（官方確認），"
                         f"距反應日 {E[0]} 只剩 {E[1]} 個交易日，財報前 {EARN_PRE} 個交易日不新進場")
            else:
                line += '\n    ' + plan(x, rs)
                if E and E[1] <= EARN_PRE: line += f"\n    ⚠ 財報預估日 {e['date']}（未確認），距反應日 {E[1]} 個交易日：先查公司 IR，官方確認在 {EARN_PRE} 個交易日內就不進場"
        else:
            line += f"\n    收盤 {r['c']:.6g}，SMA50 {r['ma']:.6g}，策略目標倉位 {r['tgt']*100:.0f}%"
            if tag == '加碼':
                line += '\n    ↳ 這是波動度調倉，不是新買進：實戰帳戶不動作（交易規則只在「買進」進場、每檔一筆 1% 風險；照 1% 再買一次同一檔風險會變約 2%）'
            elif tag == '減碼':
                line += '\n    ↳ 這是波動度調倉：實戰帳戶不動作（交易規則只在觸硬停損或收盤跌破 SMA50 時出場）'
        hits.append(line)
    print(f"[{label}] 資料更新 {upd}，共 {len(d.get('list', []))} 檔，訊號 {len(hits)} 個（帳戶 {EQ:,.0f} 美金，每筆風險 1%）")
    if closed and newest and newest < closed:  # 〔57〕天天 (165)：美股約 4 個買進訊號有 1 個隔天收盤就失效
        print(f"  ⏳ 美股資料停在 {newest.month:02d}-{newest.day:02d}（{closed.month}/{closed.day} 已收盤、還沒進）：買進要等台北約 11:45 新資料確認還在 50 日線上再下單；"
              f"離出場價 <3% 的持有檔：{'、'.join(edge) if edge else '沒有'}，請用券商收盤價自己對")
    if late:
        print(f"  ⚠ 舊訊號：最新應有 {want} 的 K，{len(late)} 檔最後一根比它舊（最新到 {newest}）。以下訊號可能和前一天重複，今天的 K 還沒進來，先別照著下單")
    for s in hits: print('  ' + s)
    for s in earn_exit: print('  📅 ' + s)
    if near: print(f"  🎯 持有中、離 50 日線不到 1 個 ATR（{'、'.join(f'{k} {v:.2f}（下一根收盤 ≤ {p:.6g} 就出）' for v, k, p in sorted(near))}）：歷史上約一半在 5 個交易日內收盤跌破 50 日線出場（天天 12-25 ㉚，{'美股約 55%' if kind == 'us' else '加密約 48～59%'}）。只提醒、不是新規則，照停損與收盤破線出場；出場價可先設價格提醒")
    for s in quiet: print('  （沒有訊號）' + s)
    if manual: print(f"  ⚠ 疑似拆股／配股、人工確認（今天不出訊號；先查公司公告和新聞，真的暴跌就照硬停損出場）：{'、'.join(manual)}")
    if skipped: print(f"  K 線停更（落後超過 {US_MAXLAG if kind == 'us' else CRYPTO_MAXLAG} {'個交易日' if kind == 'us' else '天'}）、不出訊號：{'、'.join(skipped)}")

base = 'https://raw.githubusercontent.com/Zac9319/invest-radar/'

# 資料日一行（皮皮 12-26 第 8 輪草稿；三叔 12-27 依使用者授權選 08:10 資料落後方案 (c) 後併入）：08:10 通知第一行先寫兩個市場最後一根 K 是哪天、落後幾天，
# 使用者在手機上一眼就知道今天的訊號是不是用舊資料算的。「應該要有哪天」和 check() 同一套：加密＝昨天（UTC），美股＝us_want()（美東 22:00 後要當天）。
# 最後一根取全部檔裡最新的那天（同 check() 的 newest；個別停更的檔照舊在各市場段落列出）。只多讀一次兩個 json，不改任何訊號
def data_day_line(now_utc=None):
    now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
    try:
        from zoneinfo import ZoneInfo; ny = now_utc.astimezone(ZoneInfo('America/New_York'))
    except Exception:
        ny = now_utc - datetime.timedelta(hours=5)
    parts, behind = [], False
    for url, name, kind in ((base + 'data-crypto/crypto50.json', '加密', 'crypto'), (base + 'data/us50.json', '美股', 'us')):
        try:
            d = json.load(urllib.request.urlopen(url, timeout=30))
            last = max(datetime.date(1970, 1, 1) + datetime.timedelta(days=int(x['t'][-1])) for x in d.get('list', []) if x.get('t'))
        except Exception as e:
            parts.append(f"{name}讀不到（{str(e)[:40]}）"); behind = True; continue
        want = us_want(ny) if kind == 'us' else now_utc.date() - datetime.timedelta(days=1)
        lag = (trade_days_between(last, want) if kind == 'us' else (want - last).days) if last < want else 0
        behind = behind or lag > 0
        cl = us_closed(ny) if kind == 'us' else None  # 〔57〕寬限內（lag 0）但最新收盤已收、資料還沒進
        parts.append(f"{name}最後 K {last.month}/{last.day}（{'✓ 最新' if not lag else '落後 %d %s' % (lag, '個交易日' if kind == 'us' else '天')}"
                     f"{'；%d/%d 已收盤、還沒進，買進待確認' % (cl.month, cl.day) if cl and last < cl and not lag else ''}）")
    return '📅 資料日：' + ' · '.join(parts) + ('。落後的市場，下面的訊號可能是用舊 K 算的，先別照著下單' if behind else '')

if __name__ == '__main__':  # 被 import（例如 tools/signals_log.py）時不自動抓資料
    print(data_day_line())
    earn, eupd = load_earnings()
    check(base + 'data-crypto/crypto50.json', '加密前50', 'crypto')
    check(base + 'data/us50.json', '美股前50', 'us', earn)
    if earn is None: print(f"  （財報守門未啟用：earnings.json 讀不到，{eupd[:60]}）")
    else: print(f"  （財報守門：earnings.json {eupd}，{sum(1 for v in earn.values() if v.get('confirmed'))} 檔官方確認）")
