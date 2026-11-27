// Plain-English explanations and formulas for each indicator, shown on the Help page.
// The formulas mirror backend/app/indicators/definitions.py — keep the two in sync
// when changing thresholds, windows or weights there.

export interface Ramp {
  calm: number;
  stress: number;
}

export interface IndicatorHelp {
  /** What the indicator measures, in one or two sentences. */
  what: string;
  /** Why it matters for crash risk. */
  why: string;
  /** Where the data comes from. */
  source: string;
  /** How the displayed reading is calculated (one line per step). */
  value: string[];
  /** How the 0–100 stress score is calculated (one line per step). */
  score: string[];
  /** How to read it: calm vs stressed levels. */
  reading: string;
  /**
   * Set when the score is a single ramp of the displayed value, so the page can show a
   * worked example with today's number. Two-part scores leave this unset because the
   * API doesn't return their second input.
   */
  ramp?: Ramp;
  /** Shown instead of a worked example when `ramp` is unset. */
  noExampleReason?: string;
}

export const INDICATOR_HELP: Record<string, IndicatorHelp> = {
  vix: {
    what:
      "The VIX is the market's expectation of how much the S&P 500 will swing over the next 30 days, " +
      "worked out from S&P 500 option prices. It's often called the \"fear index\".",
    why:
      "When investors get nervous they pay more for options that protect against falls, which pushes the VIX up. " +
      "It spikes during almost every sell-off.",
    source: "Yahoo Finance, ticker ^VIX (Cboe Volatility Index), daily close.",
    value: ["Reading = VIX closing level (annualised % volatility expected over 30 days)"],
    score: ["Score = ramp(VIX, calm = 15, stress = 35)"],
    reading:
      "Below 15 is calm (score 0). 20–25 is normal-to-nervous. Above 35 is extreme stress (score 100), " +
      "seen in 2008, 2020 and other acute crises.",
    ramp: { calm: 15, stress: 35 },
  },
  vix_term: {
    what:
      "Compares near-term fear (the 30-day VIX) with longer-term fear (the 3-month VIX3M). " +
      "Normally the 3-month figure is higher, because more can go wrong over a longer period.",
    why:
      "When the ratio goes above 1.0 (called \"backwardation\"), traders are paying more for protection this month " +
      "than for the next three. That flip is typical of acute sell-offs.",
    source: "Yahoo Finance, tickers ^VIX and ^VIX3M, daily closes. ^VIX3M starts in 2006.",
    value: ["Reading = VIX ÷ VIX3M"],
    score: ["Score = ramp(VIX ÷ VIX3M, calm = 0.88, stress = 1.05)"],
    reading:
      "Around 0.85–0.90 is a normal, calm market (score 0). Above 1.0 means near-term fear is higher than " +
      "longer-term fear. 1.05 or above scores 100.",
    ramp: { calm: 0.88, stress: 1.05 },
  },
  credit: {
    what:
      "The extra yield investors demand to lend to medium-quality (Baa-rated) companies instead of " +
      "the US government for 10 years.",
    why:
      "Lenders are often quicker than stock investors to price in trouble. Widening spreads mean they see more " +
      "risk of companies defaulting, and stocks usually follow.",
    source: "FRED series BAA10Y (Moody's Baa corporate bond yield minus the 10-year Treasury yield), daily.",
    value: ["Reading = Baa corporate yield − 10-year Treasury yield (percentage points)"],
    score: [
      "Level part = ramp(spread − its lowest value in the past 2 years (504 trading days), calm = 0.25, stress = 1.5)",
      "Change part = ramp(spread − spread 63 trading days ago, calm = 0, stress = +0.75)",
      "Score = 50% × level part + 50% × change part",
    ],
    reading:
      "Within a quarter-point of its 2-year low is calm; 1.5 points or more above it is stressed. A rise of 0.75 " +
      "percentage points within about three months scores the change part at 100. The level is measured from the " +
      "spread's own recent low rather than a fixed number because Baa bonds mature in about 25 years, not 10, so " +
      "the gap between 10- and 30-year Treasury yields shifts the spread's normal level for years at a time. A " +
      "spread that stays high long enough becomes the new baseline and stops scoring. In 2022 the spread only rose " +
      "from about 1.9% to 2.2%: that sell-off was driven by interest rates, not credit, so this indicator stayed low.",
    noExampleReason:
      "The score also depends on the spread's 2-year low and its 3-month change, which the dashboard doesn't show, " +
      "so only today's reading and score are given.",
  },
  fin_conditions: {
    what:
      "The Chicago Fed's National Financial Conditions Index (NFCI) combines 105 measures of how easy it is " +
      "to borrow, lend and raise money: across money markets, bond markets, stock markets and banks.",
    why:
      "Crashes are much more damaging when credit dries up. Tight financial conditions mean stress can spread " +
      "from markets into the wider economy.",
    source:
      "FRED/ALFRED series NFCI, weekly (released on Wednesdays). Uses each week's value as first published, " +
      "not today's revised history; see the note on data at the bottom of this page.",
    value: ["Reading = NFCI (0 = average conditions since 1971; positive = tighter than average)"],
    score: ["Score = ramp(NFCI, calm = −0.5, stress = +0.5)"],
    reading:
      "−0.5 or lower means very easy conditions (score 0). 0 is average. +0.5 or higher is tight, " +
      "seen in 2008 and briefly in March 2020 (score 100).",
    ramp: { calm: -0.5, stress: 0.5 },
  },
  trend: {
    what:
      "Whether the S&P 500 is in a downtrend: how far it is below its 200-day average, and how far it has " +
      "fallen from its high over the last year.",
    why:
      "Most large crashes happen once a market is already trending down. A falling market that is also below " +
      "its long-term average confirms the selling is broad and persistent.",
    source: "Yahoo Finance, ticker ^GSPC (S&P 500 index), daily close.",
    value: ["Reading = S&P 500 ÷ highest close over the last 252 trading days − 1 (shown in %)"],
    score: [
      "Trend part = ramp(S&P 500 ÷ 200-day average − 1, calm = +5%, stress = −10%)",
      "Drawdown part = ramp(drawdown from 1-year high, calm = −3%, stress = −20%)",
      "Score = 50% × trend part + 50% × drawdown part",
    ],
    reading:
      "An index 5% above its 200-day average and within 3% of its high scores 0. Being 10% below the 200-day " +
      "average and 20% off the high (a bear market) scores 100.",
    noExampleReason:
      "The score also depends on the gap to the 200-day average, which the dashboard doesn't show, " +
      "so only today's reading and score are given.",
  },
  yield_curve: {
    what:
      "The gap between the 10-year Treasury yield and the 3-month Treasury bill yield. Normally long-term rates " +
      "are higher; when short-term rates are higher the curve is \"inverted\".",
    why:
      "An inverted curve has come before every US recession since the late 1960s. The danger window is usually " +
      "when the curve starts to re-steepen after an inversion, as the Fed cuts rates into a slowdown.",
    source: "FRED series T10Y3M (10-year minus 3-month Treasury), daily.",
    value: ["Reading = 10-year Treasury yield − 3-month Treasury yield (percentage points)"],
    score: [
      "Inversion part = ramp(curve, calm = +0.5, stress = −1.0)",
      "After-inversion part (only if the curve was below 0 at any point in the last 504 trading days, about 2 years, " +
        "and the recession that followed isn't already over) = 50 + 50% × ramp(curve − its 2-year low, calm = 0, stress = +1.5)",
      "Score = the higher of the two parts",
    ],
    reading:
      "+0.5 or more with no recent inversion scores 0. A deeply inverted curve (−1.0) scores 100. After an " +
      "inversion, the score stays at 50 or more for up to two years, rising toward 100 as the curve re-steepens. " +
      "Once a recession has come and gone (the Sahm rule shows unemployment clearly falling again), the old inversion " +
      "is forgotten, so the recovery isn't scored as a new warning. A new inversion starts the memory again.",
    noExampleReason:
      "The score also depends on the curve's lowest point over the last 2 years and on whether a recession has " +
      "since ended, which the dashboard doesn't show, so only today's reading and score are given.",
  },
  sahm: {
    what:
      "The Sahm rule compares the latest 3-month average unemployment rate with its lowest 3-month average " +
      "over the previous 12 months.",
    why:
      "A rise of 0.5 percentage points or more has signalled the start of every US recession since 1970. " +
      "Recessions are when the deepest bear markets happen.",
    source:
      "FRED series SAHMREALTIME, monthly (after the jobs report). It's built from unemployment figures as first " +
      "published, so it isn't affected by later revisions.",
    value: ["Reading = 3-month average unemployment − lowest 3-month average in the prior 12 months (pp)"],
    score: [
      "Score = ramp(Sahm reading, calm = 0, stress = 0.5)",
      "…except 0 once the recession is clearly over: the reading has fallen 0.4 or more below its 1-year peak, " +
        "and that peak reached 0.5",
    ],
    reading:
      "0 or below is calm (score 0). 0.5 or above is the recession signal (score 100). After a recession the reading " +
      "stays high for about a year even while unemployment falls, because it compares with a 12-month low that " +
      "still includes pre-recession months. Scoring the recovery as 0 stops that echo from looking like a new warning.",
    noExampleReason:
      "The score also depends on the reading's 1-year peak, which the dashboard doesn't show, so only today's " +
      "reading and score are given.",
  },
  valuation: {
    what:
      "The total market value of US companies' stock compared with the size of the economy (GDP), often called " +
      "the \"Buffett indicator\".",
    why:
      "Expensive markets don't cause crashes on their own, but they fall further when something goes wrong, " +
      "because there's more optimism to unwind.",
    source:
      "FRED/ALFRED series NCBEILQ027S (market value of US non-financial companies' stock at each quarter end, " +
      "$ millions) and GDP ($ billions), both quarterly and released with a delay; both use each quarter's value as " +
      "first published. The S&P 500 (Yahoo Finance ^GSPC) updates the stock value daily; it tracks NCBEILQ027S " +
      "closely (0.98 correlation in quarterly changes) but is an approximation.",
    value: [
      "Stock market value today = latest quarterly value × (S&P 500 today ÷ S&P 500 at that quarter's end)",
      "Reading = (stock market value today ÷ 1,000) ÷ GDP × 100 (stock value as % of GDP)",
    ],
    score: [
      "Percentile = where today's ratio ranks against every earlier reading since 1990 (needs 5 years of history)",
      "Score = ramp(percentile, calm = 50th, stress = 95th)",
    ],
    reading:
      "At or below its historical median scores 0. Higher than 95% of past readings scores 100. " +
      "Because the stock value moves with the market every day, the reading falls during a crash instead of " +
      "waiting months for the next quarterly figure. The quarter-end S&P 500 close was already public when each " +
      "figure was released, and the percentile only uses data available on each date, so the backtest can't see " +
      "the future. " +
      "Since about 2015 the ratio has spent much of its time above its 2000 dot-com peak, so this score has " +
      "mostly sat near 100. That is a genuine record, not a fault. Ranking against a shorter window or a " +
      "long-term trend lowers the score, but in testing it cost the early warnings before the 2000 and 2007 " +
      "crashes. Treat a high score here as \"expensive market, bigger fall if something breaks\", not as a " +
      "timing signal.",
    noExampleReason:
      "The score depends on the ratio's historical percentile, which the dashboard doesn't show, " +
      "so only today's reading and score are given.",
  },
  breadth: {
    what:
      "Compares the equal-weight S&P 500 (every company counts the same) with the normal S&P 500 " +
      "(the biggest companies count most), over the last 6 months.",
    why:
      "When the equal-weight index lags, gains are coming from a handful of giant companies while most stocks " +
      "struggle. Narrow, top-heavy rallies are more fragile.",
    source: "Yahoo Finance, tickers RSP (equal-weight S&P 500 ETF) and SPY (S&P 500 ETF). RSP starts in 2003.",
    value: ["Reading = (RSP ÷ SPY today) ÷ (RSP ÷ SPY 126 trading days ago) − 1 (shown in %)"],
    score: ["Score = ramp(reading, calm = 0%, stress = −8%)"],
    reading:
      "0% or higher means most stocks are keeping up (score 0). −8% or lower means the rally is very narrow (score 100).",
    ramp: { calm: 0, stress: -8 },
  },
};

/**
 * Names, groups and weights from definitions.py, used only when the backend can't be
 * reached; normally the help panel uses the live values from the API.
 */
export const INDICATOR_FALLBACK: { key: string; name: string; group: "trigger" | "fragility"; weight: number; unit: string }[] = [
  { key: "vix", name: "Volatility (VIX)", group: "trigger", weight: 0.15, unit: "index pts" },
  { key: "vix_term", name: "Volatility term structure", group: "trigger", weight: 0.1, unit: "VIX / VIX3M" },
  { key: "credit", name: "Credit spreads", group: "trigger", weight: 0.15, unit: "% (Baa - 10y)" },
  { key: "fin_conditions", name: "Financial conditions (NFCI)", group: "trigger", weight: 0.1, unit: "index" },
  { key: "trend", name: "Market trend", group: "trigger", weight: 0.15, unit: "% from 1y high" },
  { key: "yield_curve", name: "Yield curve", group: "fragility", weight: 0.12, unit: "% (10y - 3m)" },
  { key: "sahm", name: "Labor market (Sahm rule)", group: "fragility", weight: 0.08, unit: "pp" },
  { key: "valuation", name: "Valuation (market cap / GDP)", group: "fragility", weight: 0.1, unit: "% of GDP" },
  { key: "breadth", name: "Market breadth", group: "fragility", weight: 0.05, unit: "% (6m, EW vs CW)" },
];

/** The same ramp as the backend: calm → 0, stress → 100, clipped to 0–100. */
export function rampRaw(x: number, r: Ramp): number {
  return ((x - r.calm) / (r.stress - r.calm)) * 100;
}

export function clip(x: number): number {
  return Math.min(100, Math.max(0, x));
}
