-- ============================================================
-- Risk-analytics schema for Text-to-SQL benchmark (PostgreSQL / Amazon RDS)
-- Matches the metadata docs in metadata/schemas/*.md
-- ============================================================

DROP TABLE IF EXISTS trades CASCADE;
DROP TABLE IF EXISTS counterparty_exposure CASCADE;
DROP TABLE IF EXISTS portfolios CASCADE;
DROP TABLE IF EXISTS counterparties CASCADE;

CREATE TABLE counterparties (
    counterparty_id   VARCHAR(36)   NOT NULL PRIMARY KEY,
    legal_name        VARCHAR(255)  NOT NULL,
    sector            VARCHAR(100)  NOT NULL,
    region            VARCHAR(50)   NOT NULL,
    credit_rating     VARCHAR(10)   NOT NULL,
    onboarding_date   DATE          NOT NULL,
    is_active         BOOLEAN       DEFAULT TRUE,
    parent_entity     VARCHAR(255)
);

CREATE TABLE portfolios (
    portfolio_id    VARCHAR(36)   NOT NULL PRIMARY KEY,
    portfolio_name  VARCHAR(200)  NOT NULL,
    desk            VARCHAR(100)  NOT NULL,
    strategy        VARCHAR(100)  NOT NULL,
    base_currency   VARCHAR(3)    NOT NULL,
    inception_date  DATE          NOT NULL,
    is_active       BOOLEAN       DEFAULT TRUE
);

CREATE TABLE counterparty_exposure (
    exposure_id       VARCHAR(36)   NOT NULL PRIMARY KEY,
    counterparty_id   VARCHAR(36)   NOT NULL REFERENCES counterparties(counterparty_id),
    portfolio_id      VARCHAR(36)   NOT NULL REFERENCES portfolios(portfolio_id),
    asset_class       VARCHAR(100)  NOT NULL,
    notional_amount   DECIMAL(18,2) NOT NULL,
    currency          VARCHAR(3)    NOT NULL,
    exposure_date     DATE          NOT NULL,
    risk_rating       VARCHAR(10)   NOT NULL,
    region            VARCHAR(50)   NOT NULL,
    is_collateralized BOOLEAN       DEFAULT FALSE
);

CREATE TABLE trades (
    trade_id         VARCHAR(36)   NOT NULL PRIMARY KEY,
    portfolio_id     VARCHAR(36)   NOT NULL REFERENCES portfolios(portfolio_id),
    counterparty_id  VARCHAR(36)   NOT NULL REFERENCES counterparties(counterparty_id),
    trade_date       DATE          NOT NULL,
    maturity_date    DATE          NOT NULL,
    asset_class      VARCHAR(100)  NOT NULL,
    notional         DECIMAL(18,2) NOT NULL,
    currency         VARCHAR(3)    NOT NULL,
    mark_to_market   DECIMAL(18,2) NOT NULL,
    status           VARCHAR(20)   NOT NULL
);

CREATE INDEX idx_exposure_date   ON counterparty_exposure(exposure_date);
CREATE INDEX idx_exposure_region ON counterparty_exposure(region);
CREATE INDEX idx_exposure_cp     ON counterparty_exposure(counterparty_id);
CREATE INDEX idx_exposure_rating ON counterparty_exposure(risk_rating);
CREATE INDEX idx_trades_status   ON trades(status);
CREATE INDEX idx_trades_maturity ON trades(maturity_date);
CREATE INDEX idx_trades_desk     ON trades(portfolio_id);
