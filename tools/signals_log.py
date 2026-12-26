"""訊號紀錄（空檔任務池「訊號成績單資料」）：每天把 08:10 同一套 50 日均線訊號存進 signals.json，並回填之後的結果。

用法：python3 tools/signals_log.py <crypto50.json> <us50.json> <舊 signals.json 或 -> <輸出 signals.json> [earnings.json 或 -]
訊號判斷、停損、倉位、K 線停更、舊訊號、財報守門全部沿用 tools/ma50_signals.py（main 871153f 起的版本），不另寫一套：
  ・run()、1.5×ATR14、1% 風險、3 倍上限
  ・停更門檻：加密應有 UTC 昨天的 K、落後 > CRYPTO_MAXLAG 天不出訊號；美股用 us_want() 與 trade_days_between()、落後 > US_MAXLAG 個交易日不出訊號
  ・舊訊號：沒被跳過但最後一根比應有日期舊 → lag 欄位 > 0（08:10 會標「可能和前一天重複」）；同一根 K 的訊號 id 相同，不會重複記
  ・財報守門（交易規則第 5 條）：earn_info()＋EARN_PRE，只有官方確認的才標 blocked（訊號照記，標「規則擋下」）
  ・拆股／配股守門（r3，皮皮 12-25 第 8 輪；為 META 2027-01-19 配 C 股先準備）：美股先過 split_fix()（剛好 1/2、1/3… 的未調整拆股自動還原），
    最新一根單日跌超過 40%、比例又對不上的（ca_check()）08:10 改印「人工確認」不出訊號，這裡也不記；
    回填結果時，若資料裡訊號那根的收盤和當初記下的收盤差了一個拆股比例（資料源事後調整、或 split_fix 還原），進場價與停損跟著換算，免得把拆股當成觸停損
    ma50_signals.py 還沒有 split_fix（第 7 項 r10 沒上）時自動略過這段，其餘照舊
"""
import json, sys, datetime
from ma50_signals import run, EQ, RISK, MAXLEV, US_MAXLAG, CRYPTO_MAXLAG, EARN_PRE, trade_days_between, us_want, earn_info, ny_now
try:
    from ma50_signals import split_fix, ca_check, SPLIT_K
except ImportError:  # 舊版 ma50_signals.py：不還原拆股、不擋疑似配股（和當時的 08:10 一致）；比例表照抄 App 的 SPLIT_K
    split_fix = lambda x: (x, []); ca_check = lambda x: (None, []); SPLIT_K = [1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10, 1 / 20, 2, 3, 4, 5, 10]  # 回填換算仍要用（資料源事後調整的情況和 08:10 版本無關）
import math

HORIZONS = (5, 10, 20)                     # 幾根 K 之後的漲跌
D0 = datetime.date(1970, 1, 1)
ds = lambda t: str(D0 + datetime.timedelta(days=t))


def want_day(mkt, now_utc=None, now_ny=None):
    """這個市場「應該要有哪天的 K」：和 ma50_signals.check() 同一個算法。"""
    if mkt == 'us': return us_want(now_ny)
    return (now_utc or datetime.datetime.now(datetime.timezone.utc)).date() - datetime.timedelta(days=1)


def find_signals(d, mkt, want, earn=None, ny_today=None):
    out = []
    for x in d.get('list', []):
        if len(x.get('c', [])) < 80: continue
        day = D0 + datetime.timedelta(days=x['t'][-1])
        lag = (trade_days_between(day, want) if mkt == 'us' else (want - day).days) if day < want else 0
        if lag > (US_MAXLAG if mkt == 'us' else CRYPTO_MAXLAG): continue      # K 線停更：tools 不出訊號，這裡也不記
        if mkt == 'us':
            x, _ = split_fix(x)
            if ca_check(x)[0] is not None: continue                            # 疑似配股／資料錯誤：08:10 印「人工確認」不出訊號，這裡也不記
        rs = run(x['o'], x['h'], x['l'], x['c']); r = rs[-1]
        act = 'buy' if r['enter'] else 'sell' if r['exit'] else ('add' if r['add'] else 'trim') if r['adj'] else None
        if not act: continue
        s = {'id': '%s:%s:%s:%s' % (mkt, x['sym'], ds(x['t'][-1]), act), 'mkt': mkt, 'sym': x['sym'], 'act': act,
             'bar': ds(x['t'][-1]), 'close': r['c'], 'sma50': round(r['ma'], 8), 'tgt': round(r['tgt'], 4),
             'vol': round(r['vol'], 4) if r['vol'] else None, 'stale': bool(x.get('stale')), 'lag': lag, 'src': d.get('updated')}
        if act in ('buy', 'add'):
            e = earn.get(x['sym']) if (earn and mkt == 'us') else None
            E = earn_info(e, ny_today) if e else None
            if E and E[1] <= EARN_PRE:
                s.update(earn=e['date'], earnConfirmed=bool(e.get('confirmed')), earnDays=E[1])
                if e.get('confirmed'): s['blocked'] = 'rule5'   # 08:10 會印「⛔ 交易規則第 5 條擋下」
            atr = sum(z['tr'] for z in rs[-14:]) / 14; stop = r['c'] - 1.5 * atr; dist = (r['c'] - stop) / r['c']
            if dist > 0:
                notional = min(EQ * RISK / dist, EQ * MAXLEV)
                s.update(entry=r['c'], stop=round(stop, 8), atr14=round(atr, 8), stopPct=round(dist * 100, 2),
                         notional=round(notional, 2), lev=round(notional / EQ, 3), riskUsd=round(notional * dist, 2), equity=EQ)
        out.append(s)
    return out


def fill_outcome(s, x):
    """依目前日 K 回填買進／加碼訊號之後的表現（假設照系統規則做，被第 5 條擋下的也算，方便比較擋得對不對）。只看訊號那根之後的 K。"""
    if s['act'] not in ('buy', 'add') or 'entry' not in s or not x: return
    t0 = (datetime.date.fromisoformat(s['bar']) - D0).days
    if t0 not in x['t']: return
    if s['mkt'] == 'us': x, _ = split_fix(x)
    i0 = x['t'].index(t0); e, st = s['entry'], s['stop']
    k = x['c'][i0] / s['close'] if s.get('close') else 1.0                  # 訊號之後才拆股：資料（調整後）和當初記下的價位差一個拆股比例 → 換算
    if k > 0 and abs(math.log(k)) >= 0.5 and any(abs(k / q - 1) < 0.12 for q in SPLIT_K): e, st = e * k, st * k; s['splitAdj'] = round(k, 6)
    c, l = x['c'], x['l']; n = len(c) - 1 - i0
    s['barsAfter'] = n
    for h in HORIZONS:
        s['r%d' % h] = round((c[i0 + h] / e - 1) * 100, 2) if n >= h else None
    rs = run(x['o'], x['h'], x['l'], x['c'])
    s['status'] = 'open'; s['exitBar'] = s['exitPx'] = s['R'] = None; s['how'] = None
    for j in range(i0 + 1, len(c)):
        if l[j] <= st:                      # 盤中觸及硬停損（跳空開低時以開盤價成交）
            px = min(st, x['o'][j]); s.update(status='closed', how='stop', exitBar=ds(x['t'][j]), exitPx=px); break
        if rs[j]['exit']:                   # 收盤跌破 SMA50 全賣
            s.update(status='closed', how='sma50', exitBar=ds(x['t'][j]), exitPx=c[j]); break
    px = s['exitPx'] if s['status'] == 'closed' else c[-1]
    s['R'] = round((px - e) / (e - st), 2) if e > st else None   # 已平倉＝實現 R，未平倉＝以最新收盤計的浮動 R
    s['last'] = c[-1]


def load_earn(path):
    if not path or path == '-': return None
    try:
        j = json.load(open(path, encoding='utf-8'))
        return {x['sym']: x for x in j.get('list', []) if x.get('sym') and x.get('date')}
    except Exception as e:
        print('earnings.json 讀不到，財報守門不標：', e); return None


def main(cpath, upath, oldpath, outpath, epath='-', now_utc=None, now_ny=None):
    now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
    now_ny = now_ny or ny_now()
    data = {'crypto': json.load(open(cpath)), 'us': json.load(open(upath))}
    earn = load_earn(epath)
    old = {'list': []}
    if oldpath != '-':
        try: old = json.load(open(oldpath))
        except Exception: pass
    sig = {s['id']: s for s in old.get('list', [])}
    added = 0
    for mkt, d in data.items():
        for s in find_signals(d, mkt, want_day(mkt, now_utc, now_ny), earn, now_ny.date()):
            if s['id'] not in sig: sig[s['id']] = s; added += 1
    bars = {(m, x['sym']): x for m, d in data.items() for x in d.get('list', [])}
    for s in sig.values():
        fill_outcome(s, bars.get((s['mkt'], s['sym'])))
    L = sorted(sig.values(), key=lambda s: (s['bar'], s['mkt'], s['sym']), reverse=True)
    out = {'updated': now_utc.isoformat(timespec='seconds'), 'schema': 2,
           'src': {m: d.get('updated') for m, d in data.items()}, 'earn': bool(earn), 'list': L}
    json.dump(out, open(outpath, 'w'), ensure_ascii=False, separators=(',', ':'))
    print('signals', len(L), 'added', added, 'open', sum(1 for s in L if s.get('status') == 'open'),
          'blocked', sum(1 for s in L if s.get('blocked')))
    return out


if __name__ == '__main__':
    main(*sys.argv[1:6])
