# Requirements: Wallet Payments v1

- **Status:** Draft, do not merge before review
- **Engineering owner:** Wenbo
- **Product owner:** Obnew

## 1. Problem

Users need to send money from the app and always know what happened to it. Support needs to see the same story. With the previous vendor, some users were charged twice and support could not explain where their money was.

Correctness matters more than speed.

## 2. Users

|---|---|
| Sender | Send money, see the balance, follow a payment, view history |
| Support agent | Look up any payment and see what happened to it |
| Recipient | Receive money in a bank account. Does not need our app |

## 3. User workflows

### Send money

1. The user enters a recipient and an amount, then confirms.
2. If the balance is too low or the amount is over the limit, the user sees why and nothing is sent.
3. Otherwise the user sees Processing, and the money is put on hold.
4. The user sees Succeeded, or sees Failed and the money becomes available again.

### Delayed payment

1. After 30 seconds, the user is told that the payment is delayed and the money is on hold.
2. After 15 minutes, support is alerted.
3. The user sees the final result once the provider confirms it.

### Support lookup

1. The agent searches by payment ID or user email.
2. The agent opens a payment and sees every step with its time.
3. The agent explains the status to the user but cannot change anything.

## 4. Functional requirements

| ID | Requirement |
|---|---|
| FR1 | A signed-in user can send a USD amount above zero and up to $500.00 to a recipient's bank account. |
| FR2 | A payment is accepted only if the available balance covers it. Available balance means the balance minus money on hold. This must hold when several payments arrive at once. |
| FR3 | Each payment attempt carries a unique key. Sending the same key again returns the original payment and does not create a new one. |
| FR4 | A user can make separate payments with the same amount and recipient. |
| FR5 | An accepted payment shows as Processing, then as Succeeded or Failed. |
| FR6 | When a payment fails, the held money returns to the available balance automatically. |
| FR7 | If the provider has not answered, the payment stays Processing and the money stays on hold. The system keeps checking until the provider confirms the result. After 15 minutes, support is alerted. A payment is never marked Failed only because of a timeout. |
| FR8 | A user can view their own payment history, newest first. A user can never see another user's payments. |
| FR9 | A support agent can search by payment ID or user email and see every step of a payment with its time. Support access is read-only. |
| FR10 | If a payment is still Processing after 30 seconds, the user is told that it is delayed, that the money is on hold and that they should not send it again. The balance shows available and on-hold amounts separately. |

## 5. Non-functional requirements

| ID | Area | Target |
|---|---|---|
| NFR1 | Response time | 95% of payment requests are confirmed as accepted or rejected within 1 second. |
| NFR2 | Completion time | When the provider is responding normally, 95% of payments reach a final status within 30 seconds. |
| NFR3 | Throughput | The system handles a peak of 60 payments per second. 500,000 payments a day averages about 6 per second, with an assumed peak of 10 times the average. |
| NFR4 | Balance accuracy | The balance shown and used for checks is always current. |
| NFR5 | History freshness | History and the support timeline can lag by up to 5 seconds. |
| NFR6 | Audit | Ledger entries are never edited or deleted. Corrections are new entries. |
| NFR7 | Retention | Payment records are kept for 7 years (assumed, see section 7). The most recent 24 months are searchable in the app. Older records may be archived and retrieved on request. |

## 6. Out of scope for v1

- Refunds. The design must allow them later.
- Real top-ups. Wallets start with test balances.
- Currencies other than USD
- Scheduled payments
- Cancelling a payment in progress

## 7. Assumptions and open questions

| Item | Type | Owner |
|---|---|---|
| How long payment records must be kept. Using 7 years until confirmed. | Open question | Obnew, with compliance |
| "Most payments finish in 30 seconds" is read as 95%. | Assumption | Obnew to confirm |
| "A few seconds" of history lag is read as 5 seconds. | Assumption | Obnew to confirm |
| The most recent 24 months of payments are searchable in the app. | Assumption | Obnew to confirm |
| Peak load is 10 times the daily average. | Assumption | Wenbo, to check with a load test |
| Who can settle a payment if the provider never gives a final answer? Support access is read-only. | Open question | Obnew |
| The payout provider is a stub that can be slow, fail or not answer. | Assumption | Wenbo |

## 8. Acceptance examples

1. A user taps Send twice because the screen froze, and both requests carry the same key. One payment exists.
2. A user deliberately sends a friend $20 twice. Two payments exist.
3. A user has $100 and sends two $80 payments at the same moment. Exactly one is accepted.
4. The provider rejects a payment. The user sees Failed and the available balance is restored.
5. The provider does not answer for 15 minutes. The payment still shows Processing, the money stays on hold and support is alerted. When the provider later confirms success, the payment shows Succeeded and the money is not returned.