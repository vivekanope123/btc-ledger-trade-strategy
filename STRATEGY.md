# STRATEGY.md — BTC Ledger bot: diversified basket + circuit breaker

## The problem as it stands

The final window (2026-12-11T12:15Z → 2026-12-14T12:00Z) is recorded **after**
entries close, so no entry can know its prices in advance. The practice
leaderboard is dominated by schedules fitted to the practice window itself: a
perfect-foresight dynamic program over the practice candles reaches final BTC
1.4373 with 48 switches, and the top entries sit at 1.4371 — 99.8% of that
optimum. A schedule like that is a lottery ticket on unseen data (its ~50
blind trades would each pay 0.6% in fees for a coin flip). This bot does the
opposite: it is fully adaptive, decides only from the candles it has already
seen, and is tuned for a good score on *any* 72-hour window, not for the
practice window's exact shape.

## What the data says

On the practice window (2026-12-01 → 2026-12-04, 288 fifteen-minute candles):

- All three assets end up 7–10% vs BTC, but the move is concentrated in the
  last ~48 steps; the first ~230 steps are flat noise (±2–3% swings).
- 15-minute returns are mean-reverting (lag-1 return autocorrelation −0.13
  to −0.16). The swings that the hindsight DP harvests are not predictable
  causally: a rolling hindsight DP that re-optimises over the history seen so
  far scores 0.81–0.98 on the practice window, and single-asset momentum
  rotation scores 0.86–0.96 — both worse than doing nothing clever. The
  kit's momentum baseline (440 trades) scores 0.62. Churn destroys value at
  0.3% per trade.
- Buy-and-hold of one asset scores 1.03–1.07. An equal-weight basket of all
  three does better: it captures the broad rally from the first candle and
  its worst drawdown (2.45%) is about half any single asset's, because the
  assets' idiosyncratic swings partly cancel.

## The rules

1. **Enter at once, fully invested, equal-weight.** Each asset is bought on
   its first line (ETH 34%, SOL 33%, RAY 33% of total holdings). The final
   window may miss a candle (up to 2% of steps per asset), so an asset whose
   first candle is missing is bought on its first available line within the
   first 24 steps, at whatever share of the BTC balance is still free (never
   below the 20% minimum); after step 24 no new position is opened.
2. **Hold.** No rotation, no momentum exits, no trailing stops, no re-entry.
   Every tested active variant — momentum rotation, rolling DP, mean-reversion
   dip-buying, per-asset stops, re-entry after the breaker — scores worse on
   the practice window and on block-bootstrapped windows.
3. **One circuit breaker.** If total holdings fall to 96% of their peak (a
   4% equity drawdown), liquidate everything on the three lines of that step
   and never re-enter. The score is final BTC times (1 − worst drawdown), so
   capping the drawdown at ~4% is worth more than the last few percent of a
   falling market. On a time-reversed practice window (rally first, then a
   fall) the breaker lifts the score from 0.826 to 0.919.
4. **No dust rule is needed.** A 100% sell always sells the whole position
   (the replay caps the quantity at the position held), so no dust is left
   behind; and after the breaker there is nothing to re-enter into.

## Ledger mirror

The bot tracks its own BTC balance, quantities, pending fills and latest
closes with exact integers, following the replay's rules: fills at the next
candle's open, 0.3% fee, sells capped at the position held. A fill lands at
the start of the next step, before any line of that step, so at a step
boundary every pending order is first applied at an estimate (the asset's
latest close) and corrected to the exact fill when that asset's line arrives
with its true open. Decisions therefore use the same holdings the replay does.

## Validation

Practice window (exact replay, confirmed by `grade-local --driver process`):
final BTC **1.0817**, score **1.0552**, worst drawdown **2.45%**, 3 trades.
(The previous entry, a patient single-asset trend holder, scored 1.0463 with
final BTC 1.0982, drawdown 4.73%, 6 trades.)

Robustness on 60 block-bootstrapped 288-step windows per regime (blocks of
24 steps, joint across assets, preserving autocorrelation and correlation;
same windows for both bots), mean score:

| regime | this bot | old trend holder |
|---|---|---|
| zero-drift (returns demeaned) | 0.963 | 0.943 |
| as recorded (+8% drift) | 1.053 | 1.029 |
| mild bear (−0.02%/step) | 0.985 | 0.966 |
| bear (−0.05%/step) | 0.934 | 0.917 |
| bull (+0.05%/step) | 1.242 | 1.109 |

The new bot beats the old one in every regime, including a time-reversed
practice window in the sense that its breaker saves 9 points there (0.919 vs
0.826 without the breaker); the old bot's momentum gate does better on that
one adversarial window (0.978) by staying out of a front-loaded fall, but
gives back far more in rallies (bull 1.109 vs 1.242). Parameters were chosen
on the bootstrap plateau (4% breaker beats 3%, 5%, 6% and 8% on balance),
not on a single-window spike.

## Running it

```sh
python3 main.py < candles.jsonl   # one JSON candle per line on stdin
```

Standard library only. Deterministic: the same candles always give the same
decisions, so the two grading runs agree.
