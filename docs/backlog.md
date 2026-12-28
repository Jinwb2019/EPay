# Sprint 1 backlog

One issue is one branch, one PR and one Claude Code session. Finish the issues in order.

**Every issue is done when** its own checks pass, `./mvnw verify` passes in CI, the contracts still match, and you have read the whole diff yourself.

**If you fall behind,** cut D6-2 first, then D6-3. Never cut the tests in D3-2, D4-3 or D5-3.

## D2-1: Set up the repository, build and CI

**Goal:** Every PR is built and tested automatically.

**You write:** `CLAUDE.md` with versions, commands and our rules.
**Claude writes:** Maven modules for gateway, payment, ledger and activity (Java 21, Spring Boot 3.5.16, Spring Cloud 2025.0.3), and the GitHub Actions workflow.

**Done when**
- [ ] CI runs `./mvnw verify` on every PR
- [ ] `main` cannot be changed without a PR and passing CI
- [ ] A PR with a failing test cannot be merged

## D2-2: Save and read a payment

**Goal:** One small feature works from request to database. Covers FR-1.

**You write:** the controller, service and database code for `POST /v1/payments` and `GET /v1/payments/{paymentId}`, and the first Flyway migration.
**Claude writes:** the PostgreSQL test setup with Testcontainers.

**Notes:** Only the `CREATED` status for now. Until D7-1, the user comes from a temporary `X-User-Id` header.

**Done when**
- [ ] Both responses match `payment-api.yaml`
- [ ] An amount of 0 or 50,001 cents returns 400
- [ ] An integration test runs against real PostgreSQL

## D2-3: Run it on Kubernetes behind the gateway

**Goal:** The feature from D2-2 works in a local cluster.

**You write:** the Dockerfile, and the Deployment, Service and health checks for Payment.
**Claude writes:** the kind cluster setup, PostgreSQL in the cluster and the smoke test script.

**Done when**
- [ ] One command deploys everything to a new kind cluster
- [ ] A payment can be created and read through the gateway
- [ ] After deleting the Payment pod, it comes back and the data is still there

## D3-1: Make payment requests safe to repeat

**Goal:** A double tap creates one payment. Covers FR-3 and FR-4.

**You write:** the insert with `ON CONFLICT (user_id, client_key) DO NOTHING`, the row count check and the comparison with the original request.
**Claude writes:** extra test cases after yours pass.

**Done when**
- [ ] 50 identical requests at once create one payment, and all 50 get the same ID
- [ ] The same key with a different amount returns 409
- [ ] Two different keys with the same amount and recipient create two payments

## D3-2: Hold money in Ledger

**Goal:** A user can never spend more than their available balance. Covers FR-2 and NFR-4.

**You write:** `PUT /internal/v1/holds/{paymentId}`, with the row lock and balance check, and the concurrency tests.
**Claude writes:** `GET /v1/balance`, the migration and test accounts.

**Done when**
- [ ] 50 holds of $80 at once on a $100 account: exactly one is accepted
- [ ] The held amount equals the sum of active holds after every test
- [ ] The same hold sent 50 times at once saves one hold
- [ ] Removing `FOR UPDATE` makes a test fail (try it, then put it back)

## D3-3: Connect Payment to Ledger

**Goal:** A new payment ends up `HELD` or `REJECTED`.

**You write:** the call to Ledger and the status changes, each naming the status it expects.
**Claude writes:** the HTTP client from `ledger-api.yaml`.

**Done when**
- [ ] Enough balance gives 202 and `HELD`
- [ ] Too little balance gives 422 and `REJECTED`, and the same key gets the same answer again
- [ ] If Ledger is down, the user gets 202 and the payment stays `CREATED`
- [ ] Two workers changing the same status: only one succeeds

## D4-1: Build the provider stub

**Goal:** A fake provider that can misbehave on demand.

**You write:** its contract, `contracts/provider-api.yaml`: send a payout, and look up a payout by our key.
**Claude writes:** the stub.

**Done when**
- [ ] The same key twice pays once and returns the same result
- [ ] Tests can make it slow, reject, pay but lose the reply, or be down

## D4-2: Call the provider safely

**Goal:** A payment is never sent twice and never marked `FAILED` by a timeout. Covers FR-5 and FR-7.

**You write:** saving `SUBMITTING` before the call, and handling each kind of answer.
**Claude writes:** timeout and circuit breaker settings with Resilience4j.

**Done when**
- [ ] Success gives `SUCCEEDED`, and a rejection gives `FAILED`
- [ ] A timeout leaves the payment `SUBMITTING`
- [ ] When the provider pays but the reply is lost, the money moves once

## D4-3: Continue stuck payments

**Goal:** Every payment recovers after a crash or an outage. Covers FR-7 and FR-10.

**You write:** the recovery job, using `FOR UPDATE SKIP LOCKED`.
**Claude writes:** the `delayed` field, and the 15-minute alert as a metric and log entry.

**Done when**
- [ ] A test stops the service at each non-final status, and each payment then finishes correctly
- [ ] Two servers running the job do not repeat each other's work
- [ ] After 12 hours, it asks for the result but no longer sends again

## D5-1: Save and publish events

**Goal:** Every status change reaches Kafka, even after a crash.

**You write:** saving the event in the same transaction as the status, and the publisher.
**Claude writes:** the Kafka setup and a test that checks events against `payment-event.schema.json`.

**Done when**
- [ ] With Kafka stopped, payments still work, and the events arrive after it returns
- [ ] The events of one payment arrive in sequence order
- [ ] A metric shows the age of the oldest unsent event

## D5-2: Take or release held money

**Goal:** Ledger finishes what the hold started. Covers FR-6 and NFR-6.

**You write:** the consumer, with the balance change and `processed_events` in one transaction.
**Claude writes:** the consumer settings and error handling, with a dead-letter topic for events that keep failing.

**Done when**
- [ ] `PaymentSucceeded` takes the money and adds two matching ledger entries
- [ ] `PaymentFailed` makes the money available again
- [ ] The same event sent twice changes the balance once
- [ ] A broken event goes to the dead-letter topic and does not block the others

## D5-3: Prove no money is lost or created

**Goal:** One test for the whole flow, with failures.

**You write:** the checks that must always be true.
**Claude writes:** the test that runs 200 payments with random slow, rejected and lost replies.

**Done when**
- [ ] Every payment reaches a final status
- [ ] Total debits equal total credits
- [ ] The provider's total equals the total of all `SUCCEEDED` payments
- [ ] No active holds remain

## D6-1: Build payment history (Team B)

**Goal:** Users can see their history. Covers FR-8 and NFR-5.

**You do:** review only. Team B is a separate Claude Code session that sees `contracts/` and the docs, not the Payment or Ledger code.
**Team B writes:** the Couchbase consumer with CAS, the index and `GET /v1/activity`.

**Done when**
- [ ] Repeated, late and overlapping events give the right result
- [ ] The latest 50 payments use the `user_history` index
- [ ] Your review has at least three comments, each fixed or answered

## D6-2: Build the support timeline (Team B)

**Goal:** Support can see every step of a payment. Covers FR-9.

**You do:** review only.
**Team B writes:** `GET /v1/support/payments/{paymentId}` and the email search, with a fixed list of test users until D7-1.

**Done when**
- [ ] A payment shows all its steps, oldest first, with internal statuses
- [ ] Emails do not appear in any log

## D6-3: Handle a breaking change

**Goal:** Change a contract without breaking the other team.

**Situation:** Team B asks you to replace `recipientName` with separate first and last names.

**You write:** your reply to Team B, the rollout plan and the contract change.

**Done when**
- [ ] Old and new events both work during the change
- [ ] The plan says what happens to events already saved in the outbox
- [ ] Payment and Activity can be deployed in either order

## D7-1: Add login

**Goal:** Every request comes from a known user.

**You write:** the token checks in the gateway and in each service.
**Claude writes:** the Keycloak setup with test users and a support role.

**Done when**
- [ ] A request without a valid token gets 401
- [ ] The `X-User-Id` header is gone from all code, and sending it has no effect
- [ ] The email search uses Keycloak instead of the fixed list

## D7-2: Check who may see what

**Goal:** Users see only their own data. Covers FR-8 and FR-9.

**You write:** the ownership and role checks, with a test for each rule.
**Claude writes:** the service token for calls from Payment to Ledger.

**Done when**
- [ ] Reading another user's payment returns 404
- [ ] A normal user gets 403 on support pages
- [ ] A user token cannot call `/internal` paths, even without the gateway

## D7-3: Demo and retro

**Goal:** Show Dana a working system and learn from the sprint.

**You do:** run the demo and write the retro.

**Done when**
- [ ] All five acceptance examples in `requirements.md` pass in the local cluster
- [ ] A 5-minute demo includes one failure and its recovery
- [ ] The retro lists what went well, what did not, and one change for Sprint 2
