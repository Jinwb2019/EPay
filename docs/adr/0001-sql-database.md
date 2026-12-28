# ADR 0001: SQL database for Payment and Ledger

- **Date:** 2026-12-23
- **Owner:** Wenbo
- **Decision:** PostgreSQL 18, with a separate database for each service

## 1. What we need

| Need | Comes from | Must have? |
|---|---|---|
| Two holds at once never overspend an account | FR-2, NFR-4 | Yes |
| Two requests with the same key create one payment | FR-3 | Yes |
| A status and its event are saved together | Outbox, design section 3 | Yes |
| 60 payments per second at peak | NFR-3 | Yes |
| Fast search for the few rows still in progress, among millions of finished ones | Recovery job and event publisher | Nice to have |
| Safe schema changes | Day 10 production migration | Nice to have |
| Available as a managed service on AWS | Sprint 2 | Yes |

## 2. Options

We compared **PostgreSQL** and **MySQL (InnoDB)**. Both are mature, open source, supported by Spring and offered on Amazon RDS.

Not considered: Oracle and SQL Server, because of license cost. Distributed SQL databases, because 60 payments per second does not need them.

## 3. Test of the riskiest operations

The test script is `spike.py`. Each result below came from the same code on both databases.

**Correctness**

| Test | PostgreSQL | MySQL |
|---|---|---|
| 50 holds of $80 at once on a $100 account, **without** a row lock | 48 accepted (wrong) | 50 accepted (wrong) |
| Same test, **with** `SELECT ... FOR UPDATE` | 1 accepted | 1 accepted |
| 50 inserts at once with the same key and a unique constraint | 1 payment saved | 1 payment saved |
| Can the transaction continue after a duplicate-key error? | No, it must be rolled back | Yes |

**Load: 20 connections placing holds for 10 seconds, middle result of 3 runs**

| Test | PostgreSQL | MySQL |
|---|---|---|
| Spread over 1,000 accounts | 2,652 per second, 95% within 14 ms | 2,118 per second, 95% within 15 ms |
| All on one account | 895 per second, 95% within 70 ms | 768 per second, 95% within 32 ms |

**Limits of this test.** It ran on a small 2-core machine with default settings, using PostgreSQL 16.16 and MySQL 8.0.46, which are older than the versions we would deploy. It shows that both are far above 60 per second. It does not show which one is faster in general.

## 4. Comparison

| Topic | PostgreSQL | MySQL |
|---|---|---|
| Must-have needs | All met | All met |
| Index only the rows still in progress | Yes, with partial indexes | No direct equivalent |
| Failed schema change | Most changes roll back fully | Each change commits on its own, so a migration can stop halfway |
| Duplicate-key error | Cancels the transaction. Needs `ON CONFLICT DO NOTHING` | Transaction can continue |
| Team experience | Already used at work | Would be new |

## 5. Decision

We choose **PostgreSQL 18**.

1. **Partial indexes** keep the recovery job and event publisher fast as finished payments pile up.
2. **Schema changes that roll back** make production migrations safer.
3. **Existing experience** matters in a short sprint.

Speed is not a reason. Both passed easily. MySQL would also have been a sound choice, and a team that already ran it should keep it.

We chose version 18 over 19 because 19 came out only in November 2026.

## 6. Consequences

- **Always lock the account row** before checking the balance. The test shows what happens without it.
- **Insert payments with `ON CONFLICT DO NOTHING`**, then read the existing row if nothing was inserted. Catching the error inside the transaction does not work. Always name the conflict columns and check the row count. Zero rows means the payment already exists, so return it and do nothing else.
- **Partitioning needs care later.** On a table split by month, PostgreSQL requires the month column in every unique constraint, so `(user_id, client_key)` alone would no longer be allowed. We will not partition in v1. If we do later, the keys move to their own table.
- **To check on Day 9:** that Amazon RDS offers PostgreSQL 18 in our region.

## 7. When to revisit

- Peak load goes above 1,000 payments per second.
- One account receives so many payments that they queue behind its lock.