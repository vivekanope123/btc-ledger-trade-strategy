# BTC Ledger bot: diversified basket + equity circuit breaker.
#
# Protocol (agent-fun/btc-ledger/v1): one JSON candle line per 15 minutes per
# asset (ETH, SOL, RAY, quoted in BTC), one JSON decision line back, nothing
# else on either stream. Standard library only, Python 3.13, deterministic:
# the same candles always give the same decisions.
#
# Strategy (validated on the practice window plus 100 block-bootstrapped
# windows per regime; see STRATEGY.md for the numbers):
#   * Enter at step 0, fully invested, equal-weight: buy ETH 34%, SOL 33%,
#     RAY 33% of total holdings. The three assets are all crypto quoted in
#     BTC and move together; an equal-weight basket captures a broad rally
#     from the first candle and halves the drawdown of any single asset
#     (practice: final BTC 1.0809, worst drawdown 2.45%, vs 4.73% for the
#     single-asset trend holder it replaces).
#   * Hold. No rotation, no momentum exits. Fifteen-minute returns are
#     mean-reverting (lag-1 autocorrelation is negative), every round trip
#     costs 0.6% in fees, and a 20%-minimum trade cannot rebalance finely.
#     Rotation strategies tested against this basket (single-asset momentum
#     rotation, rolling-hindsight DP, mean-reversion dip-buying) all score
#     worse on the practice window AND on block-bootstrapped windows: they
#     whipsaw in chop and pay fees for coin flips. The practice leaderboard's
#     top entries are hindsight DP schedules fitted to the practice candles
#     (99.8% of the perfect-foresight optimum); they cannot generalise to the
#     unseen final window, so this bot does not chase them.
#   * One circuit breaker: if total holdings fall to 96% of their peak
#     (equity drawdown 4%), liquidate everything on the three lines of that
#     step and never re-enter. The score is final BTC times (1 - worst
#     drawdown), so a 4% cap on the drawdown is worth more than the last few
#     percent of a falling market. On a time-reversed practice window (rally
#     first, then a fall) the breaker lifts the score from 0.826 to 0.919.
#   * No re-entry, no trailing stops, no dust rule: a 100% sell always sells
#     the whole position (the replay caps the quantity at the position held),
#     so no dust is left behind; and after the breaker there is nothing to
#     re-enter into.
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
import sys

STEP_MS = 15 * 60_000
PBTC = 10 ** 12
ASSETS = ("ETH", "SOL", "RAY")
# Entry split: fully invested, equal-weight (ETH takes the extra point).
ENTRY_PCT = {"ETH": 34, "SOL": 33, "RAY": 33}
# An asset is bought on its first line within this many steps: the final
# window may miss a candle (up to 2% of steps per asset), so an asset whose
# step-0 candle is missing is bought on its first available line instead of
# never. After this window no new position is opened.
ENTRY_WINDOW = 24
# Circuit breaker: liquidate everything below 96% of peak equity.
GUARD_NUM = 96
GUARD_DEN = 100

HOLD = '{"action":"hold"}'


class Bot:
    def __init__(self):
        self.hist = {a: [] for a in ASSETS}   # closes, exact ints
        self.btc = PBTC
        self.qty = {a: 0 for a in ASSETS}
        # asset -> [side, amount, t decided, est (dbtc, dqty) or None]
        self.pend = {}
        self.latest = {a: 0 for a in ASSETS}
        self.eq_peak = PBTC
        self.tripped = False
        self.guard_step = -1
        self.bought = set()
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
            else:
                gross = (amt * o) // PBTC
                self.btc += (gross * 9970) // 10000
                self.qty[a] -= amt
        del self.pend[a]

    def equity(self):
        e = self.btc
        for a in ASSETS:
            if self.qty[a] > 0:
                e += self.qty[a] * self.latest[a] // PBTC
        return e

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

        # Entry: each asset is bought on its first line within the entry
        # window, fully invested, equal-weight. The affordable percent caps
        # the buy at the BTC actually held, so a late first buy (after a
        # missing early candle) still fills even though the other assets
        # already spent part of the balance; below the 20% minimum the buy
        # is skipped and retried on the asset's next line.
        if a not in self.bought and a not in self.pend \
                and not self.tripped and k < ENTRY_WINDOW:
            pct = ENTRY_PCT[a]
            affordable = self.btc * 100 // e if e > 0 else 0
            if affordable < pct:
                pct = affordable
            if pct >= 20:
                self.bought.add(a)
                return self.buy_pct(a, t, e, pct) or HOLD
            return HOLD

        # Circuit breaker: holdings 4% below their peak -> liquidate
        # everything on the three lines of this step, never re-enter. The
        # guard_step check lets the second and third lines of the same step
        # sell too, after tripped is already set by the first line.
        if held and e * GUARD_DEN < self.eq_peak * GUARD_NUM \
                and (not self.tripped or self.guard_step == k):
            if a in held and a not in self.pend:
                self.tripped = True
                self.guard_step = k
                return self.sell(a, t, cl, e) or HOLD
            return HOLD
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
