# Table: public.counterparties

## DDL
```sql
CREATE TABLE public.counterparties (
    counterparty_id   VARCHAR(36)   NOT NULL COMMENT 'Unique counterparty identifier',
    legal_name        VARCHAR(255)  NOT NULL COMMENT 'Legal entity name of the counterparty',
    sector            VARCHAR(100)  NOT NULL COMMENT 'Industry sector',
    region            VARCHAR(50)   NOT NULL COMMENT 'Geographic region of domicile',
    credit_rating     VARCHAR(10)   NOT NULL COMMENT 'Current internal credit rating',
    onboarding_date   DATE          NOT NULL COMMENT 'Date the counterparty was onboarded',
    is_active         BOOLEAN       DEFAULT TRUE COMMENT 'Whether the relationship is active',
    parent_entity     VARCHAR(255)  COMMENT 'Ultimate parent legal entity, if part of a group'
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| counterparty_id | VARCHAR(36) | Unique counterparty identifier | `x9y8z7w6-...` |
| legal_name | VARCHAR(255) | Legal entity name | `Meridian Capital Group`, `Deutsche Finanz AG`, `Pacific Securities Ltd` |
| sector | VARCHAR(100) | Industry sector | `Banking`, `Insurance`, `Hedge Fund`, `Sovereign`, `Corporate` |
| region | VARCHAR(50) | Geographic region | `AMER`, `EMEA`, `APAC`, `LATAM` |
| credit_rating | VARCHAR(10) | Current internal credit rating | `AAA`, `AA`, `A`, `BBB`, `BB`, `B`, `CCC`, `D` |
| is_active | BOOLEAN | Active relationship flag | `TRUE`, `FALSE` |

## Relationships
- Referenced by `public.counterparty_exposure` on `counterparties.counterparty_id = counterparty_exposure.counterparty_id`

## Common Query Patterns
- Active counterparties: `WHERE is_active = TRUE`
- By sector: `GROUP BY sector`
- Sub-investment grade: `WHERE credit_rating IN ('BB','B','CCC','D')`
- By region: `WHERE region = 'APAC'`
