# Architecture decision records

Each record explains one important decision: what we needed, what we compared, what we chose and what it costs us.

## When to write one

Write a record when a decision is hard to change later, or when a new team member would ask "why did you do it this way?"

## When to test before deciding

Run a small test when a decision is:

- **Risky:** it affects money, security or data loss.
- **Hard to change later:** for example, the choice of database.
- **Uncertain:** the documentation alone does not settle it.

Test the riskiest operation, not everything. Keep the script next to the record, and write down the limits of the test.

## Records

| Number | Decision | Status |
|---|---|---|
| [0001](0001-sql-database.md) | SQL database for Payment and Ledger | Accepted |
| [0002](0002-nosql-database.md) | NoSQL database for Activity | Accepted |