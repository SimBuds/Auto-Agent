-- Journal schema, version 1. Applied once by journal.py when the file is new.
-- Money is stored in whole cents so sums are exact.

CREATE TABLE bets (
    id           INTEGER PRIMARY KEY,
    placed_on    TEXT    NOT NULL,                       -- YYYY-MM-DD
    book         TEXT    NOT NULL,
    sport        TEXT,
    event        TEXT    NOT NULL,
    selection    TEXT    NOT NULL,
    odds         REAL    NOT NULL CHECK (odds > 1),      -- decimal odds
    stake_cents  INTEGER NOT NULL CHECK (stake_cents > 0),
    currency     TEXT    NOT NULL DEFAULT 'CAD',
    result       TEXT    CHECK (result IN ('win', 'loss', 'push', 'void')),
    payout_cents INTEGER CHECK (payout_cents >= 0),      -- what came back, stake included
    settled_on   TEXT,
    note         TEXT,
    -- a bet is open (all three NULL) or settled (all three set)
    CHECK ((result IS NULL) = (payout_cents IS NULL) AND (result IS NULL) = (settled_on IS NULL))
);

CREATE TABLE trades (
    id          INTEGER PRIMARY KEY,
    opened_on   TEXT    NOT NULL,
    account     TEXT    NOT NULL,
    lane        TEXT    NOT NULL CHECK (lane IN ('stock', 'option', 'crypto')),
    symbol      TEXT    NOT NULL,
    side        TEXT    NOT NULL CHECK (side IN ('long', 'short')),
    quantity    REAL    NOT NULL CHECK (quantity > 0),
    multiplier  INTEGER NOT NULL DEFAULT 1 CHECK (multiplier > 0),   -- 100 for a standard option contract
    open_price  REAL    NOT NULL CHECK (open_price > 0),
    fees_cents  INTEGER NOT NULL DEFAULT 0 CHECK (fees_cents >= 0),  -- open and close fees together
    currency    TEXT    NOT NULL DEFAULT 'CAD',
    close_price REAL    CHECK (close_price >= 0),
    closed_on   TEXT,
    note        TEXT,
    CHECK ((close_price IS NULL) = (closed_on IS NULL))
);

-- One row per settled bet or closed trade, with its result in cents.
-- Every report reads this view, so profit is defined in one place.
CREATE VIEW settled AS
SELECT 'bet' AS kind, id, 'bet' AS lane, currency, settled_on,
       stake_cents,
       payout_cents - stake_cents AS profit_cents,
       result = 'win' AS won
FROM bets
WHERE result IS NOT NULL
UNION ALL
SELECT 'trade', id, lane, currency, closed_on,
       NULL,
       CAST(ROUND((close_price - open_price) * quantity * multiplier
                  * CASE side WHEN 'long' THEN 1 ELSE -1 END * 100) AS INTEGER) - fees_cents,
       NULL
FROM trades
WHERE close_price IS NOT NULL;
