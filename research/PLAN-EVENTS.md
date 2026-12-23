# Company-event test: plan fixed before any result was seen (23/12/2026)

**Question:** do public company filings (SEC) point to stocks that beat S&P 500 over the following days, after costs?

**Data:** SEC insider-transactions data sets (Form 4) and SEC financial-statement data sets (numbers exactly as filed, with filing dates). Prices are the same Yahoo file as the first test. A filing counts from the close of its filing day; the buy is at the next open.

**Tradable that day:** real price of at least $5, average trading of at least $2M a day, a year of history. Cost per round trip: 0.2% when trading is $10M+ a day, otherwise 0.4%. Up to 6 new stocks a day. No second position in a stock already held. Gaps fill at the open, and a stop fills before anything else.

**Setups:**
- I1 at least 3 different officers or directors bought on the open market within 30 days (biggest total first)
- I2 the CEO or CFO bought at least $100,000 (biggest first)
- I3 officers and directors together bought at least $1M within 30 days (biggest first)
- F1 quarterly profit far above a year earlier: the change is at least 2x its own usual variation (last 8 quarterly reports, at least 6), and revenue is up (biggest surprise first)
- F2 revenue up 15%+ and growing faster than in the previous quarterly report, profit positive and up (fastest growth first)
- F3 F1, and the price is above its 50 and 200 day averages

Insider purchases: Form 4, code P, trade no more than 30 days before filing, reported price within 50% of the market price. People who are only 10% owners do not count. Reports: 10-Q only; the fourth quarter appears only inside the annual report and is not used.

**Exits, 12 tests:** B = trailing stop 3 ATR below the highest close, up to 60 trading days. H = hold up to 120 trading days with a fixed stop 5 ATR below the entry.

**Stage 1, signals from 2016 whose longest possible trade ends by 31/12/2022. All must hold:**
1. at least 300 trades
2. average result above S&P 500 over the same days, p < 0.05 after Holm correction for 43 tries: these 12, the 17 of the first test, and 14 rule versions tried on 2026 data (bootstrap over whole quarters)
3. average result above the average tradable stock, p < 0.05
4. ahead of S&P 500 in at least 5 of the 7 years

**Stage 2, signals from 2023, opened once and only for tests that passed stage 1:** average above zero; above S&P 500 with p < 0.05 after Holm for the tests that got here; above the average tradable stock; still above S&P 500 with double cost; still above S&P 500 with only stocks that trade $10M+ a day.

**Known gaps:** failed companies are mostly missing from the prices. The market often learns the results from a press release days before the 10-Q, so F1-F3 buy late.
