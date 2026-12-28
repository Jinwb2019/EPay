# ADR 0002: NoSQL database for Activity

- **Accepted:** 2026-12-27
- **Owner:** Wenbo
- **Decision:** Couchbase Server 8.0, Community Edition

## 1. What we need

Activity stores one document per payment, with all of its steps inside. It is a copy built from events, so it can be rebuilt (see section 5) and is never used for balances.

| Need | Comes from | Must have? |
|---|---|---|
| Latest 50 payments for a user, newest first | FR-8 | Yes |
| One payment with every step, by payment ID | FR-9 | Yes |
| Add a step safely when events repeat, arrive late or overlap | Design section 4 | Yes |
| About 240 updates per second at peak (60 payments, about 4 events each) | NFR-3 | Yes |
| Steps can carry different fields | Failure reasons, provider details | Nice to have |
| Support can ask new kinds of questions later | FR-9 | Nice to have |
| Runs the same way locally, in test and in production | Our environment plan | Nice to have |

At 500,000 payments a day, 24 months is about 365 million documents. At roughly 1 KB each, that is about 365 GB before indexes.

## 2. Options

| Topic | Couchbase | MongoDB | DynamoDB |
|---|---|---|---|
| Must-have needs | Tested, except the update rate (see section 4) | Met on paper | Met on paper |
| Latest 50 for a user | Index on user and time | Index on user and time | Key or index on user and time |
| New kinds of questions | Add an index, SQL-like queries | Add an index, flexible queries | Usually needs a new index planned around the question |
| Running it | We run it, or pay for a hosted service | We run it, or pay for a hosted service | AWS runs it |
| Local development | Same database everywhere | Same database everywhere | A local emulator |
| Tied to one cloud | No | No | Yes, AWS |
| Team experience | Already used at work | New | New |

Not considered: Cassandra, which suits far higher write volumes. Redis, which keeps data in memory and would be costly for a long history.

**Baseline: PostgreSQL with a JSON column.** We already run PostgreSQL, and at this size it would meet every need with one less system to operate.

## 3. Decision

We choose **Couchbase**.

1. **Existing experience.** 
2. **It fits how we read.** A payment's timeline is a direct lookup by key, and history is one indexed query.
3. **SQL-like queries** make new support searches easy to write.

**Mark up.** The choice of nosql is mainly because of trying to practice.

## 4. Test of the riskiest operations

Run `./run_activity_check.sh`. It starts Couchbase Community Edition 8.0.1 in Docker, runs `activity_check.py` and removes everything afterwards.

**Applying events**

| Test | Expected | Result |
|---|---|---|
| Four events with two repeats, in all 180 arrival orders | 4 steps in order, status `SUCCEEDED` | Pass, 0 of 180 wrong |
| 20 different events for one payment at the same moment | All 20 steps kept | Pass, 20 steps kept, 0 errors |

In an earlier run on Couchbase's simulator, we removed the conflict check on purpose. Only 7 of the 20 steps were kept, so the test does detect the problem.

**Latest 50 payments for one user, out of 200,000**

| | Index used | Documents read | Time |
|---|---|---|---|
| Without our index | Primary index | 200,000 | About 1.4 s |
| With `(userId, createdAt DESC)` | `user_history` | 50 | About 4 ms |

**How documents read is measured.** Community Edition does not return query profiles, so the script counts the index entries scanned, using the index service's own statistics. The query returns fields that are not in the index, so each entry scanned means one document read. `EXPLAIN` shows which index was used. The statistics are published shortly after each query, so the script waits until the count stops changing.

**Limits of this test**

- It ran on one node with 200,000 payments, far fewer than the 365 million in section 1.
- It did not measure the update rate. We check 240 updates per second in the Day 11 load test.

## 5. Consequences

- **Every update uses CAS.** Reading a document also returns its version number, called CAS. We send it back when saving. If the document changed in between, Couchbase refuses the save, and we read it again and retry.
- **The index `(userId, createdAt DESC)` is required** from the first release.
- **History can lag slightly behind the documents,** because Couchbase updates indexes in the background. NFR-5 allows 5 seconds. Lookups by payment ID do not use the index and are always current.
- **Times are stored as milliseconds since 1970.** JSON has no date type, and Java prints times with a varying number of digits, which can sort wrongly as text.
- **Every event must carry enough to create the document:** user ID, recipient name, amount and creation time. This goes into the event contract.
- **Community Edition has limits:** up to 5 nodes, 4 cores per node, no index replicas, no encryption at rest, and not all of the latest bug fixes. This is fine for practice. A real payment system should use the Enterprise Edition or the hosted service.
- **The Kubernetes operator is an Enterprise product,** so we write our own StatefulSet for a single node.
- **The bucket needs two settings on a single Community Edition node:** the `couchstore` storage engine, because the default in version 8.0 (Magma) is Enterprise only, and zero replicas, because a single node has nowhere to put a copy. The StatefulSet setup must use both.
- **Wait for every service at startup.** The data service is ready before the query and index services. Kubernetes readiness checks and tests must wait for all three.
- **Losing the disk means rebuilding.** With no replica, there is only one copy of the data. We rebuild it by sending the events in Payment's `outbox_events` table to Kafka again. Those rows must be kept for at least 24 months, even after they are published. Ledger's `processed_events` rows must be kept as long, so that Ledger skips the repeats.
- **It needs a lot of memory.** The test alone sets aside 1.25 GB. On Day 9 we decide whether test and production share one node with separate buckets.

## 6. When to revisit

- Running Couchbase costs more effort or memory than the feature is worth.
- We need a feature that only the Enterprise Edition has.
