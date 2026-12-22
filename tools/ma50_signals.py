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

def check(url, label, max_age):
    # K 線停更守門（天天㉓／皮皮⑩：XMR 停在 2024-02-20 仍被當新資料）：最後一根比今天（UTC）舊超過 max_age 天就不出訊號
    today = datetime.datetime.now(datetime.timezone.utc).date()
    try:
        d = json.load(urllib.request.urlopen(url, timeout=30))
    except Exception as e:
        print(f"[{label}] 讀不到資料：{e}"); return
    upd = d.get('updated', '?'); hits = []; skipped = []
    for x in d.get('list', []):
        if len(x.get('c', [])) < 80: continue
        rs = run(x['o'], x['h'], x['l'], x['c']); r = rs[-1]
        day = datetime.date(1970, 1, 1) + datetime.timedelta(days=x['t'][-1])
        if (today - day).days > max_age:
            skipped.append(f"{x['sym']}（{day}）"); continue
        tag = '買進' if r['enter'] else '全部賣出' if r['exit'] else ('加碼' if r['add'] else '減碼') if r['adj'] else None
        if not tag: continue
        line = f"{tag} {x['sym']}（K棒日 {day}{'，舊資料' if x.get('stale') else ''}）"
        if tag in ('買進', '加碼'): line += '\n    ' + plan(x, rs)
        else: line += f"\n    收盤 {r['c']:.6g}，SMA50 {r['ma']:.6g}，策略目標倉位 {r['tgt']*100:.0f}%"
        hits.append(line)
    print(f"[{label}] 資料更新 {upd}，共 {len(d.get('list', []))} 檔，訊號 {len(hits)} 個（帳戶 {EQ:,.0f} 美金，每筆風險 1%）")
    for s in hits: print('  ' + s)
    if skipped: print(f"  K 線停更超過 {max_age} 天、不出訊號：{'、'.join(skipped)}")

base = 'https://raw.githubusercontent.com/Zac9319/invest-radar/'
check(base + 'data-crypto/crypto50.json', '加密前50', 3)  # 加密 24 小時交易，昨天的 K 應該要有
check(base + 'data/us50.json', '美股前50', 5)  # 美股含週末＋休市（如 12-24 後接聖誕、週末）
