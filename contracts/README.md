# Contracts

What our services send each other. Change these files first, by PR, and the code second.

| File | Owner | Used by |
|---|---|---|
| `payment-api.yaml` | Payment | The app |
| `ledger-api.yaml` | Ledger | The app (balance), Payment (holds) |
| `activity-api.yaml` | Activity | The app (history), support screens |
| `payment-event.schema.json` | Payment | Ledger, Activity |



## Shared rules

- **Money** is whole cents, with the currency beside it.
- **Identity** comes from the login token, never from the request.
- **Errors** use the standard problem format, with a `code` for programs to check.
- **Times** are readable dates in the APIs, and milliseconds since 1970 in events, which is how Activity stores them.
- **Paths** starting with `/internal` are never exposed by the gateway.

## Changing a contract

| Change | Safe? | How |
|---|---|---|
| Add an optional field | Yes | Consumers ignore fields they do not know |
| Add a new event type or status | Only if consumers are ready | Update the consumers first |
| Remove or rename a field, or change its type or meaning | No | Publish a new version beside the old one, move the consumers, then retire the old one |
