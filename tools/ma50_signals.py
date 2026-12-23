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
    try:
        d = json.load(urllib.request.urlopen(url, timeout=30))
    except Exception as e:
        print(f"[{label}] 讀不到資料：{e}"); return
    upd = d.get('updated', '?'); hits = []; skipped = []; late = []; earn_exit = []; newest = None
    for x in d.get('list', []):
        if len(x.get('c', [])) < 80: continue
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
        if not tag: continue
        unit = '個交易日' if kind == 'us' else '天'
        line = f"{tag} {x['sym']}（K棒日 {day}{'，舊資料' if x.get('stale') else ''}{('，落後 %d %s' % (lag, unit)) if lag else ''}）"
        if tag in ('買進', '加碼'):
            e = earn.get(x['sym']) if earn else None
            if E and E[1] <= EARN_PRE and e.get('confirmed'):
                line += (f"\n    ⛔ 交易規則第 5 條擋下：財報 {e['date']}{'盤後' if e.get('time') == 'amc' else '盤前'}（官方確認），"
                         f"距反應日 {E[0]} 只剩 {E[1]} 個交易日，財報前 {EARN_PRE} 個交易日不新進場")
            else:
                line += '\n    ' + plan(x, rs)
                if E and E[1] <= EARN_PRE: line += f"\n    ⚠ 財報預估日 {e['date']}（未確認），距反應日 {E[1]} 個交易日：先查公司 IR，官方確認在 {EARN_PRE} 個交易日內就不進場"
        else: line += f"\n    收盤 {r['c']:.6g}，SMA50 {r['ma']:.6g}，策略目標倉位 {r['tgt']*100:.0f}%"
        hits.append(line)
    print(f"[{label}] 資料更新 {upd}，共 {len(d.get('list', []))} 檔，訊號 {len(hits)} 個（帳戶 {EQ:,.0f} 美金，每筆風險 1%）")
    if late:
        print(f"  ⚠ 舊訊號：最新應有 {want} 的 K，{len(late)} 檔最後一根比它舊（最新到 {newest}）。以下訊號可能和前一天重複，今天的 K 還沒進來，先別照著下單")
    for s in hits: print('  ' + s)
    for s in earn_exit: print('  📅 ' + s)
    if skipped: print(f"  K 線停更（落後超過 {US_MAXLAG if kind == 'us' else CRYPTO_MAXLAG} {'個交易日' if kind == 'us' else '天'}）、不出訊號：{'、'.join(skipped)}")

base = 'https://raw.githubusercontent.com/Zac9319/invest-radar/'
if __name__ == '__main__':  # 被 import（例如 tools/signals_log.py）時不自動抓資料
    earn, eupd = load_earnings()
    check(base + 'data-crypto/crypto50.json', '加密前50', 'crypto')
    check(base + 'data/us50.json', '美股前50', 'us', earn)
    if earn is None: print(f"  （財報守門未啟用：earnings.json 讀不到，{eupd[:60]}）")
    else: print(f"  （財報守門：earnings.json {eupd}，{sum(1 for v in earn.values() if v.get('confirmed'))} 檔官方確認）")
