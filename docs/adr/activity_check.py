"""Checks the riskiest Activity operations on Couchbase.

Uses the bucket "activity" on a throwaway Couchbase container. See ADR 0002 for how to run it.
"""
import base64, itertools, json, os, sys, threading, time, urllib.request
from datetime import timedelta
from couchbase.auth import PasswordAuthenticator
from couchbase.cluster import Cluster
from couchbase.diagnostics import ServiceType
from couchbase.exceptions import CASMismatchException, DocumentExistsException, DocumentNotFoundException, ServiceUnavailableException
from couchbase.options import ClusterOptions, ClusterTimeoutOptions, ReplaceOptions, WaitUntilReadyOptions

HOST = os.getenv("CB_HOST", "couchbase://localhost")
PAYMENTS, USERS = 200_000, 1_000


def apply_event(col, e, retries=200):
    """Adds one event to a payment document. Safe if events repeat, arrive late or overlap."""
    step = {"eventId": e["eventId"], "sequence": e["sequence"], "type": e["status"], "at": e["at"]}
    for _ in range(retries):
        try:
            found = col.get(e["paymentId"])
        except DocumentNotFoundException:
            doc = {"userId": e["userId"], "amountCents": e["amountCents"], "createdAt": e["createdAt"],
                   "status": e["status"], "lastSequence": e["sequence"], "steps": [step]}
            try:
                col.insert(e["paymentId"], doc)
                return
            except DocumentExistsException:
                continue  # someone else created it first: read it and try again
        doc = found.content_as[dict]
        if any(s["eventId"] == e["eventId"] for s in doc["steps"]):
            return  # already applied
        doc["steps"] = sorted(doc["steps"] + [step], key=lambda s: s["sequence"])
        if e["sequence"] > doc["lastSequence"]:
            doc["status"], doc["lastSequence"] = e["status"], e["sequence"]
        try:
            col.replace(e["paymentId"], doc, ReplaceOptions(cas=found.cas))
            return
        except CASMismatchException:
            continue  # the document changed after we read it: read it and try again
    raise RuntimeError("Gave up after too many conflicts")


def event(payment, sequence, status):
    now = int(time.time() * 1000)
    return {"eventId": f"{payment}_{sequence}", "paymentId": payment, "userId": "user_x", "amountCents": 8000,
            "createdAt": now, "at": now, "sequence": sequence, "status": status}


def check_events(col, prefix="pay_x"):
    names = ["CREATED", "HELD", "SUBMITTING", "SUCCEEDED"]
    # 1. Every possible arrival order, with two events repeated
    orders, bad = set(itertools.permutations([1, 2, 3, 4, 2, 4])), 0
    for n, order in enumerate(orders):
        pid = f"{prefix}_{n}"
        for s in order:
            apply_event(col, event(pid, s, names[s - 1]))
        doc = col.get(pid).content_as[dict]
        bad += [s["type"] for s in doc["steps"]] != names or doc["status"] != "SUCCEEDED"
        col.remove(pid)
    print(f"Repeated and late events: {len(orders)} orders, {bad} wrong -> {'PASS' if not bad else 'FAIL'}")
    # 2. Twenty different events for one payment at the same moment
    pid, errors = f"{prefix}_overlap", []
    gate = threading.Barrier(20)
    def run(s):
        gate.wait()
        try:
            apply_event(col, event(pid, s, f"STEP{s}"))
        except Exception as ex:
            errors.append(repr(ex))
    threads = [threading.Thread(target=run, args=(s,)) for s in range(1, 21)]
    [t.start() for t in threads]; [t.join() for t in threads]
    doc = col.get(pid).content_as[dict]
    ok = [s["sequence"] for s in doc["steps"]] == list(range(1, 21)) and doc["status"] == "STEP20" and not errors
    print(f"20 events at once: {len(doc['steps'])} steps kept, errors {len(errors)} -> {'PASS' if ok else 'FAIL'}")
    col.remove(pid)
    return not bad and ok


def load(col):
    now = int(time.time() * 1000)
    for start in range(0, PAYMENTS, 2_000):
        docs = {}
        for n in range(start, start + 2_000):
            at = now - n * 1000
            docs[f"pay_{n}"] = {
                "userId": f"user_{n % USERS}", "recipientName": f"Friend {n % 7}", "amountCents": 100 + n % 49_000,
                "status": "FAILED" if n % 4 == 0 else "SUCCEEDED", "lastSequence": 4, "createdAt": at,
                "steps": [{"eventId": f"evt_{n}_{s}", "sequence": s, "type": f"Step{s}", "at": at + s} for s in range(1, 5)]}
        result = col.upsert_multi(docs)
        if not result.all_ok:
            raise RuntimeError(f"Load failed: {list(result.exceptions.items())[:1]}")
    print(f"Loaded {PAYMENTS} payments")


def rest(port, path, body=None):
    """Calls a Couchbase REST API on the server."""
    req = urllib.request.Request(f"http://{HOST.split('://')[-1]}:{port}{path}", body and json.dumps(body).encode(),
                                 {"Content-Type": "application/json",
                                  "Authorization": "Basic " + base64.b64encode(b"Administrator:password").decode()})
    with urllib.request.urlopen(req, timeout=330) as resp:
        return json.load(resp)


def index_rows_returned():
    """Index entries handed to the query service so far, summed over the bucket's indexes.

    The index service publishes its counters a little after each scan, so wait until they stop changing.
    """
    def read():
        return sum(v.get("num_rows_returned", 0) for v in rest(9102, "/api/v1/stats/activity").values()
                   if isinstance(v, dict))
    last = read()
    while True:
        time.sleep(2)
        now = read()
        if now == last:
            return now
        last = now


def latest_50(label):
    """Runs the history query and reports how many documents it had to read.

    Community Edition returns no query profile, so we count the index entries the query scanned
    (from the index service stats). The query is not covered by the index, so each entry is one document read.
    """
    q = ("SELECT META(p).id, p.recipientName, p.amountCents, p.status, p.createdAt FROM `activity` p "
         "WHERE p.userId = 'user_42' ORDER BY p.userId, p.createdAt DESC LIMIT 50")
    plan = json.dumps(rest(8093, "/query/service", {"statement": "EXPLAIN " + q})["results"])
    used = "user_history" if "user_history" in plan else "#primary" if "#primary" in plan else "unknown"
    # wait for the indexes to catch up with the load, outside the measured window
    rest(8093, "/query/service", {"statement": "SELECT 1 FROM `activity` LIMIT 0", "scan_consistency": "request_plus"})
    before = index_rows_returned()
    out = rest(8093, "/query/service", {"statement": q, "timeout": "300s"})
    if out.get("status") != "success":
        raise RuntimeError(f"Query failed: {out.get('errors')}")
    read = index_rows_returned() - before
    print(f"{label}: index {used}, returned {len(out['results'])}, documents read {read}, "
          f"{out['metrics']['executionTime']}")


def run_statement(cluster, statement, attempts=30):
    """Runs a statement, waiting for the query and index services, which can start a little after the data service."""
    for n in range(attempts):
        try:
            cluster.query(statement).execute()
            return
        except ServiceUnavailableException:
            if n == attempts - 1:
                raise
            time.sleep(2)


def main():
    slow = timedelta(seconds=300)
    cluster = Cluster(HOST, ClusterOptions(PasswordAuthenticator("Administrator", "password"),
                      timeout_options=ClusterTimeoutOptions(query_timeout=slow)))
    cluster.wait_until_ready(timedelta(seconds=60),
                             WaitUntilReadyOptions(service_types=[ServiceType.KeyValue, ServiceType.Query]))
    bucket = cluster.bucket("activity")
    col = bucket.default_collection()
    ok = check_events(col)
    if "--events-only" not in sys.argv:
        load(col)
        run_statement(cluster, "CREATE PRIMARY INDEX IF NOT EXISTS ON `activity`")
        latest_50("Without our index")
        run_statement(cluster, "CREATE INDEX user_history IF NOT EXISTS ON `activity`(userId, createdAt DESC)")
        latest_50("With our index   ")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
