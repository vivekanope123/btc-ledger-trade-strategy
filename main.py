# BTC Ledger bot: patient diversified trend holder.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line per 15 minutes per
# asset (ETH, SOL, RAY, quoted in BTC), one JSON decision line back, nothing
# else on either stream. Standard library only, Python 3.13, deterministic:
# the same candles always give the same decisions.
#
# Strategy (tuned and validated on the practice window plus 100 block-bootstrapped
# windows per regime; see STRATEGY.md for the numbers):
#   * Enter once the 48-step (12h) momentum of an asset clears +0.5% with its
#     24-step momentum also positive; split equally among every asset clearing
#     the bar (100% if one, 50/50 if two, 33% each if three). A re-entry after a
#     full exit needs a stronger 48-step momentum (+3%).
#   * Hold. No momentum exits: 15-minute momentum is mostly noise (lag-1 return
#     autocorrelation is negative), and every round trip costs 0.6% in fees.
#   * Profit-armed trailing stop: once a position's close is up 4% from its fill,
#     a 3% trailing stop below its peak close arms. Before that, noise is tolerated.
#   * Equity drawdown guard: if total holdings fall 8% below their peak, liquidate
#     everything, reset the peak and wait 24 steps before re-entering.
#   * Dust close: a residual position worth under 2% of holdings (the flooring
#     leftover of a 100% sell) is closed on its own line instead of lingering.
#   * No wind-down: positions ride to the end; the replay sells them at the latest
#     close with the same fee either way.
#
# Ledger mirror: the bot tracks its own BTC balance, quantities, pending fills
# and latest closes with exact integers, following the replay's rules (fills at
# the next candle's open, 0.3% fee, sells capped at the position held). A fill
# lands at the start of the next step, before any line of that step is sent, so
# at a step boundary every pending order is first applied at an estimate (the
# asset's latest close) and then corrected to the exact fill the moment that
# asset's own line arrives with its true open. Nothing is read from anywhere
# but stdin.

import json
import math
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
ASSETS = ("ETH", "SOL", "RAY")

# Tuned parameters (see STRATEGY.md).
ENT48 = 0.005       # 48-step momentum needed to enter
ENT24 = 0.005       # 24-step momentum confirmation
REENT48 = 0.03      # 48-step momentum needed to re-enter after a full exit
ARM = 0.04          # gain from fill at which the trailing stop arms
STOP = 0.03         # trailing stop: fraction below the peak close
GUARD_NUM = 92      # equity guard: sell all below 92% of peak equity
GUARD_DEN = 100
COOL = 24           # steps to wait after a guard liquidation
DUST_NUM = 2        # dust close: position worth under 2% of holdings
DUST_DEN = 100

HOLD = '{"action":"hold"}'


class Bot:
    def __init__(self):
        self.hist = {a: [] for a in ASSETS}   # closes, exact ints
        self.btc = PBTC
        self.qty = {a: 0 for a in ASSETS}
        # asset -> [side, amount, t decided, est (dbtc, dqty) or None]
        self.pend = {}
        self.latest = {a: 0 for a in ASSETS}
        self.peak = {a: 0 for a in ASSETS}   # peak close since entry
        self.fill = {a: 0 for a in ASSETS}   # fill price (open) of current position
        self.armed = {a: False for a in ASSETS}
        self.eq_peak = PBTC
        self.cool_until = -1
        self.entered = False
        self.step = -1
        self.cur_t = None

    # -- exact ledger mirror -------------------------------------------------
    def estimate_fills(self):
        """At a step boundary every pending order has filled (or will be rejected
        for a missing candle, which its own line will reveal). Apply each at an
        estimate -- the asset's latest close -- so holdings and equity match the
        replay from the first line of the step; the exact correction follows when
        the asset's line arrives with its true open."""
        for a in ASSETS:
            p = self.pend.get(a)
            if p is None or p[3] is not None:
                continue
            side, amt, dt, _ = p
            price = self.latest[a]
            if price <= 0:
                continue
            if side == "buy":
                q = ((amt * 9970) // 10000) * PBTC // price
                if q > 0:
                    self.btc -= amt
                    self.qty[a] += q
                    p[3] = (-amt, q)
                else:
                    p[3] = (0, 0)  # assumed rejected at zero quantity
            else:
                gross = (amt * price) // PBTC
                proc = (gross * 9970) // 10000
                self.btc += proc
                self.qty[a] -= amt
                p[3] = (proc, -amt)

    def settle(self, a, t, o):
        """Correct this asset's pending order to its exact fill at this candle's
        open, or drop it as rejected when this line is more than one step after
        the decision (the asset had no candle at the next step)."""
        p = self.pend.get(a)
        if p is None:
            return
        side, amt, dt, est = p
        if est is not None:
            self.btc -= est[0]
            self.qty[a] -= est[1]
        if t == dt + STEP_MS:
            if side == "buy":
                q = ((amt * 9970) // 10000) * PBTC // o
                if q > 0:
                    self.btc -= amt
                    self.qty[a] += q
                    self.peak[a] = o
                    self.fill[a] = o
                    self.armed[a] = False
            else:
                gross = (amt * o) // PBTC
                self.btc += (gross * 9970) // 10000
                self.qty[a] -= amt
                if self.qty[a] <= 0:
                    self.peak[a] = 0
                    self.fill[a] = 0
                    self.armed[a] = False
        del self.pend[a]

    def equity(self):
        e = self.btc
        for a in ASSETS:
            if self.qty[a] > 0:
                e += self.qty[a] * self.latest[a] // PBTC
        return e

    def mom(self, a, L):
        h = self.hist[a]
        if len(h) < L + 1:
            return None
        return math.log(h[-1] / h[-1 - L])

    # -- orders --------------------------------------------------------------
    def sell(self, a, t, c, e):
        q = (e * PBTC) // c
        if q <= 0:
            return None
        self.pend[a] = ["sell", min(q, self.qty[a]), t, None]
        return '{"action":"sell","pct":100}'

    def buy_pct(self, a, t, e, pct):
        want = (e * pct) // 100
        if want > self.btc:
            return None
        self.pend[a] = ["buy", want, t, None]
        return '{"action":"buy","pct":%d}' % pct

    # -- decision ------------------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_, close = c.get("open"), c.get("close")
        if not isinstance(asset, str) or asset not in ASSETS or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        a = asset
        o, cl = int(open_), int(close)
        if self.cur_t is None or t != self.cur_t:
            self.cur_t = t
            self.step += 1
            self.estimate_fills()
        k = self.step

        self.settle(a, t, o)
        self.latest[a] = cl
        self.hist[a].append(cl)
        e = self.equity()
        if e > self.eq_peak:
            self.eq_peak = e
        held = [x for x in ASSETS if self.qty[x] > 0]
        if a in held:
            if cl > self.peak[a]:
                self.peak[a] = cl
            if (not self.armed[a] and self.fill[a] > 0
                    and cl * 100 > self.fill[a] * 104):
                self.armed[a] = True

        # Equity drawdown guard: liquidate, reset the peak, cool down.
        if held and e * GUARD_DEN < self.eq_peak * GUARD_NUM:
            if a in held and a not in self.pend:
                self.eq_peak = e
                self.cool_until = k + COOL
                return self.sell(a, t, cl, e) or HOLD
            return HOLD
        if k < self.cool_until:
            return HOLD

        # Dust close and profit-armed trailing stop, on this asset's own line.
        if a in held and a not in self.pend:
            if self.qty[a] * cl // PBTC * DUST_DEN < e * DUST_NUM:
                return self.sell(a, t, cl, e) or HOLD
            if (self.armed[a] and self.peak[a] > 0
                    and cl * 100 < self.peak[a] * 97):
                return self.sell(a, t, cl, e) or HOLD

        # Entry: split equally among every asset clearing the momentum bar.
        if not held:
            m48 = {x: self.mom(x, 48) for x in ASSETS}
            m24 = {x: self.mom(x, 24) for x in ASSETS}
            if any(v is None for v in m48.values()) or any(v is None for v in m24.values()):
                return HOLD
            quals = [x for x in ASSETS if m48[x] > ENT48 and m24[x] > ENT24]
            if self.entered:
                quals = [x for x in quals if m48[x] > REENT48]
            if quals and a in quals and a not in self.pend:
                pct = max(20, 100 // len(quals))
                self.entered = True
                return self.buy_pct(a, t, e, pct) or HOLD
        return HOLD


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(bot.decide(line) + "\n")
        out.flush()


main()
