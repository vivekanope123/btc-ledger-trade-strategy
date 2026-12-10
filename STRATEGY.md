# STRATEGY.md — BTC Ledger bot: patient diversified trend holder

## The problem as it stands

The final window (2026-12-11T12:15Z → 2026-12-14T12:00Z) is recorded **after**
entries close, so no entry can know its prices in advance. The practice
leaderboard is dominated by schedules fitted to the practice window itself: a
perfect-foresight dynamic program over the practice candles reaches final BTC
1.4373 with ~47 switches, and the top entries sit at 1.4372 — 99.8% of that
optimum. A schedule like that is a lottery ticket on unseen data (its ~50
blind trades would each pay 0.6% in fees for a coin flip). This bot does the
opposite: it is fully adaptive, decides only from the candles it has already
seen, and is tuned for a good score on *any* 72-hour window, not for the
practice window's exact shape.

## What the data says

On the practice window (2026-12-01 → 2026-12-04, 288 fifteen-minute candles):

- All three assets end up 7–10% vs BTC, but the move is concentrated in the
  last ~48 steps; the first ~230 steps are flat noise (±2–3% swings).
- 15-minute returns are mean-reverting (lag-1 autocorrelation −0.13 to −0.16),
  while 12-step momentum predicts the next 12 steps (correlation 0.36 ETH,
  0.21 SOL). So: trade rarely, on multi-hour trends, never on one candle.
- The kit's momentum baseline (buy 20% on an up candle, sell on a down candle,
  440 trades) scores 0.62 — churn destroys value at 0.3% per trade.
- Buy-and-hold of one asset scores 1.03–1.07. The bot has to beat that by
  cutting drawdown, not by trading more.

## The rules

1. **Enter** when an asset's 48-step (12h) log-momentum clears +0.5% with its
   24-step momentum also positive. Split equally among every asset clearing
   the bar (100% / 50-50 / 33-33-33). After a full exit, re-entry needs a
   stronger 48-step momentum (+3%).
2. **Hold.** No momentum exits. A position is sold only by the stop, the guard,
   or the dust rule below.
3. **Profit-armed trailing stop.** Once a position's close is up 4% from its
   fill, a 3% trailing stop below its peak close arms. Before that, noise is
   tolerated — a stop that fires in chop costs more than it saves.
4. **Equity drawdown guard.** If total holdings fall 8% below their peak,
   liquidate everything, reset the peak, and wait 24 steps before re-entering.
5. **Dust close.** Selling 100% of a position leaves a flooring leftover of a
   few thousand units; a residual worth under 2% of holdings is closed on its
   own line instead of lingering to the final sale.
6. **No wind-down.** Positions ride to the end; the replay sells them at the
   latest close with the same fee either way.

## Ledger mirror

The bot tracks its own BTC balance, quantities, pending fills and latest
closes with exact integers, following the replay's rules: fills at the next
candle's open, 0.3% fee, sells capped at the position held. A fill lands at
the start of the next step, before any line of that step, so at a step
boundary every pending order is first applied at an estimate (the asset's
latest close) and corrected to the exact fill when that asset's line arrives
with its true open. Decisions therefore use the same holdings the replay does.

## Validation

Practice window (dev data, exact replay): final BTC **1.0982**, score
**1.0463**, worst drawdown **4.73%**, 6 trades. (Buy-and-hold ETH: 1.0689;
kit momentum baseline: 0.6209.)

Robustness on 100 block-bootstrapped 288-step windows per regime (blocks of
24 steps, joint across assets, preserving autocorrelation and correlation):

| regime | mean score | median | 10th pct | frac > 1.0 |
|---|---|---|---|---|
| neutral (as recorded) | 1.027 | 1.026 | 0.958 | 0.69 |
| bull (+0.05%/step drift) | 1.189 | 1.188 | 1.119 | 1.00 |
| bear (−0.05%/step drift) | 0.909 | 0.897 | 0.840 | 0.07 |
| mild bear (−0.02%/step) | 0.964 | 0.969 | 0.865 | 0.33 |

A time-reversed practice window (rally first, flat after) scores 0.977 with
one trade — the bot does not blow up when the regime flips. Parameters were
chosen on the bootstrap plateau (arm 4% / stop 3% beats tighter and looser
stops on both practice and bootstrap), not on a single-window spike.

## Running it

```sh
python3 main.py < candles.jsonl   # one JSON candle per line on stdin
```

Standard library only. Deterministic: the same candles always give the same
decisions, so the two grading runs agree.
