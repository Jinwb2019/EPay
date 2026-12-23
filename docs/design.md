# Design: Wallet Payments v1

- **Owner:** Wenbo
- **Requirements:** [requirements.md](requirements.md)

## 1. Services

| Service | Responsibility | Data |
|---|---|---|
| Gateway | Single entry point, login check, rate limits | None |
| Payment | Payment requests, statuses, provider calls | SQL |
| Ledger | Balances, holds, ledger entries | SQL, separate database |
| Activity | User history and support timeline | NoSQL |
| Provider (stub) | Pays the recipient's bank account | None of ours |

No service reads another service's database.

## 2. Payment statuses

```
CREATED ──> HELD ──> SUBMITTING ──> SUCCEEDED
   │                     │
   └──> REJECTED         └──> FAILED
```

| Status | Meaning | User sees | Next action, also after a restart | Final? |
|---|---|---|---|---|
| `CREATED` | Request saved, hold not confirmed | Processing | Ask Ledger for the hold, using the payment ID as the key | No |
| `HELD` | Money is on hold | Processing | Save `SUBMITTING`, then call the provider with the payment ID as the key | No |
| `SUBMITTING` | The provider may have been called, result unknown | Processing | Ask the provider for the result. If it has no record, send again with the same key | No |
| `SUCCEEDED` | Provider confirmed success | Succeeded | Ledger takes the held money | Yes |
| `FAILED` | Provider confirmed failure | Failed | Ledger releases the hold | Yes |
| `REJECTED` | Ledger refused the hold | Balance too low | None. No money moved | Yes |

Rules:

- Save what we are about to do before any call we cannot undo.
- A timeout never means failure.
- Final statuses never change. A future refund is a new record.
- "Delayed" is not a status. It is calculated from `created_at`: any payment not final after 30 seconds shows the delay message, and after 15 minutes support is alerted.

## 3. Send money

| # | What happens | If it crashes just after |
|---|---|---|
| 1 | Payment checks the request and saves `CREATED` with the key from the user's app | The app retries with the same key and gets the same payment |
| 2 | Payment asks Ledger for a hold. Ledger locks the account, checks the balance and saves the hold | Payment asks again, and Ledger returns the same hold |
| 3 | Payment saves `HELD` and tells the user "Processing" | The recovery job continues the payment |
| 4 | Payment saves `SUBMITTING`, then calls the provider | The recovery job asks for the result, or sends again with the same key |
| 5 | Payment saves `SUCCEEDED` or `FAILED` | The event is saved in the same transaction, so it will still be sent |
| 6 | The event goes to Kafka | It may be sent twice |
| 7 | Ledger takes or releases the held money | It skips event IDs it has already processed |
| 8 | Activity adds the event to the timeline | It skips event IDs it has already processed |

- **Recovery job:** every few seconds, it finds payments stuck in a non-final status and continues them.
- **Key expiry:** the provider may forget a key after a while (assumed 24 hours). The recovery job stops resending 12 hours after the first attempt. After that it only asks for the result, and support takes over.
- **Events:** every status change saves an event in the same database transaction (outbox pattern).

## 4. Data model

Money is stored as whole cents, never as a decimal or floating-point number.

### Payment database

**payments**

| Column | Notes |
|---|---|
| `id` | Primary key. Also the key we send to Ledger and the provider |
| `user_id` | The sender |
| `client_key` | Key from the user's app. `(user_id, client_key)` has a unique constraint. We insert first, and if the database reports a duplicate, we return the existing payment. If the amount or recipient differs from the original, we return an error |
| `recipient_name`, `recipient_token` | The token stands for the bank account. We never store the account number |
| `amount_cents` | Must be from 1 to 50,000 |
| `currency` | Always `USD` in v1 |
| `status` | See section 2 |
| `submitted_at` | When we first saved `SUBMITTING`. Used for the 12-hour resend limit |
| `failure_reason` | Empty unless `FAILED` or `REJECTED` |
| `created_at`, `updated_at` | `created_at` drives the 30-second message and the 15-minute alert. `updated_at` changes with every status change |

Indexes: `(user_id, created_at)` for lookups, `(status, updated_at)` for the recovery job.

**outbox_events**

| Column | Notes |
|---|---|
| `id` | Primary key, used as the event ID |
| `payment_id`, `sequence` | Unique together. The sequence shows the order of events for one payment |
| `type`, `payload` | For example `PaymentSucceeded`, with its details |
| `created_at`, `published_at` | `published_at` is empty until the event is sent to Kafka |

### Ledger database

**accounts**

| Column | Notes |
|---|---|
| `id` | Primary key |
| `user_id` | Unique |
| `balance_cents`, `held_cents` | Available = balance minus held. The database rejects a held amount below zero or above the balance |

**holds**

| Column | Notes |
|---|---|
| `payment_id` | Primary key, so a payment can have only one hold |
| `account_id`, `amount_cents` | |
| `status` | `ACTIVE`, `CAPTURED` or `RELEASED` |

**ledger_entries** (rows are only added, never changed or deleted)

| Column | Notes |
|---|---|
| `id` | Primary key |
| `payment_id` | The payment that caused the entry |
| `account` | The user's account, or our internal "paid out" account |
| `direction`, `amount_cents` | `DEBIT` or `CREDIT` |
| `created_at` | |

Each completed payment adds two entries: a debit from the user and a matching credit to "paid out". Total debits must always equal total credits.

**processed_events**

| Column | Notes |
|---|---|
| `event_id` | Primary key. Saved in the same transaction as the balance change |

### Activity documents

One document per payment:

```json
{
  "_id": "pay_123",
  "userId": "user_9",
  "recipientName": "Sam",
  "amountCents": 8000,
  "status": "SUCCEEDED",
  "lastSequence": 4,
  "createdAt": "2026-12-23T20:00:00Z",
  "steps": [
    { "eventId": "evt_1", "sequence": 1, "type": "PaymentCreated", "at": "2026-12-23T20:00:00Z" },
    { "eventId": "evt_2", "sequence": 2, "type": "PaymentHeld", "at": "2026-12-23T20:00:00Z" },
    { "eventId": "evt_3", "sequence": 3, "type": "PaymentSubmitting", "at": "2026-12-23T20:00:01Z" },
    { "eventId": "evt_4", "sequence": 4, "type": "PaymentSucceeded", "at": "2026-12-23T20:00:04Z" }
  ]
}
```

- Index: `(userId, createdAt)` for history.
- A step is added only if its `eventId` is not already there.
- `status` changes only when the event's `sequence` is higher than `lastSequence`.
- Balances are never read from here. They always come from Ledger.
- Support searches by email in two steps: the login system turns the email into a user ID, then Activity finds the payments.

## 5. Where the app reads data

| Screen | Source | Why |
|---|---|---|
| Balance | Ledger | Must always be right |
| Status of one payment | Payment | Always current, even if Kafka is down |
| History list and support timeline | Activity | Can lag a few seconds |

## 6. When something is down

| What is down | Send money | What users notice | Recovery |
|---|---|---|---|
| Ledger | New payments wait in `CREATED` | Processing, then the delay message. Balances cannot be shown | The recovery job asks for the holds again with the same payment IDs |
| Provider | New payments wait in `SUBMITTING`, money on hold | Processing, then the delay message | The recovery job asks for results, or resends with the same key |
| Kafka | Works normally | History is out of date. Finished payments still show money on hold, including failed ones | Saved events are sent when Kafka returns, in order for each payment |
| Activity | Works normally | History is unavailable | It continues from its last position in Kafka |

Alert when the oldest unsent event is more than 1 minute old.

## 7. Why we use Kafka

**Problem.** When a payment changes status, Ledger and Activity must find out. They cannot read Payment's database, and Payment should not have to wait for them.

**Kafka helps** Let Payment announce what happened once, without knowing or caring who's listening.

**The outbox and Kafka do different jobs.**

| Part | Job |
|---|---|
| `outbox_events` table | Makes sure an event is never lost, by saving it in the same transaction as the status |
| Kafka | Delivers the event to every service that needs it |

**Options considered**

| Option | For | Against |
|---|---|---|
| Publisher calls each service over REST | Simple, nothing new to run | Payment must know every listener and track what each one missed |
| Kafka (chosen) | New listeners need no change in Payment. Services can be down and catch up. Past events can be read again | One more system to run. Events can arrive twice and data is briefly out of date |

**How we use it**

- One topic, `payment-events`, with the payment ID as the message key. This keeps the events of one payment in order.
- Ledger and Activity each use their own consumer group, so each reads every event at its own speed.
- Events may be delivered more than once. Consumers skip event IDs they have already processed.
- Kafka is not the permanent record. It keeps events for a limited time, and the databases hold the full history.

**What we do not use it for.** Placing a hold is a direct REST call, because Payment needs the answer before it can continue.

**Note.** With two listeners and 60 payments per second, REST calls from the outbox would be enough. I chose Kafka to practice event-driven design. It becomes worth its cost with more services, more teams or a regular need to replay events.

8. Keeping balances correct when requests overlap

Rule: a user can never spend more than their available balance, even when requests arrive at the same moment.

What goes wrong without protection. Two requests both read "held = $0", both decide there is enough money, and both write "held = $80". The second write replaces the first, so $160 is promised but only $80 is recorded. This is a lost update.

The database rule "held cannot exceed balance" does not catch it, because the recorded $80 looks valid. In our test, 50 holds of $80 were sent at once to a $100 account. Without a lock, 48 were accepted on PostgreSQL and 50 on MySQL. With a lock, exactly 1 was accepted on both. See ADR 0001.

How we prevent it. Ledger does all of this in one transaction:

Lock the account row with SELECT ... FOR UPDATE.
Return the existing hold if this payment already has one.
Check the available balance.
Save the hold and update the held amount.

Every operation that changes a balance locks the account row first, including taking and releasing held money.

Alternative. A single UPDATE that adds to the held amount only if enough is available is also safe. We chose the lock because the balance check stays in Java, where it is easier to read and extend.

Layers of protection

Layer	What it does
Business rule	States what must always be true
Row lock	Makes overlapping requests wait their turn
Database constraints	Reject impossible values and duplicate rows, but cannot catch every mistake
Automated tests	Fail in CI if someone removes the lock

Tests we must have

Many holds at once on one account: only the holds that fit the balance are accepted.
The held amount always equals the sum of the account's active holds.
The same hold requested many times at once: one hold is saved.