"""
Automated health and convergence verification for SyncWrite.

Project: CLOUD-CEP-CRDT
Backend maintenance assignment: Sherdil Khan (230610)
"""

import argparse
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


GATEWAY = "http://localhost:8080"

REPLICAS = {
    f"node{i}": f"http://localhost:{8000 + i}"
    for i in range(1, 6)
}


def get_json(url):
    with urllib.request.urlopen(url, timeout=3) as response:
        return json.loads(response.read().decode("utf-8"))


def inspect_replica(item, fetch):
    name, url = item

    try:
        health = fetch(f"{url}/healthz")

        if health.get("ok") is not True:
            return name, None, "Health check failed"

        if health.get("node") != name:
            return name, None, "Unexpected replica identity"

        document = fetch(f"{url}/doc")

        if not isinstance(document.get("text"), str):
            return name, None, "Invalid document text"

        if not isinstance(document.get("runs"), list):
            return name, None, "Invalid rich-text runs"

        return name, document, None

    except Exception as exc:
        return name, None, str(exc)


def inspect_cluster(fetch=get_json):
    messages = []
    documents = {}
    healthy = True

    # Check gateway availability.
    try:
        gateway = fetch(f"{GATEWAY}/healthz")

        if gateway.get("ok") is not True:
            raise RuntimeError("Gateway health check failed")

        messages.append("[PASS] Gateway is healthy")

    except Exception as exc:
        messages.append(f"[FAIL] Gateway: {exc}")
        healthy = False

    # Check all five replicas concurrently.
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(
            pool.map(
                lambda item: inspect_replica(item, fetch),
                REPLICAS.items(),
            )
        )

    for name, document, error in results:
        if error:
            messages.append(f"[FAIL] {name}: {error}")
            healthy = False
        else:
            documents[name] = document

            messages.append(
                f"[PASS] {name}: "
                f"{len(document['text'])} characters, "
                f"{document.get('ops', 'unknown')} operations"
            )

    if len(documents) != len(REPLICAS):
        messages.append(
            "[FAIL] Not all replicas are available"
        )

        return False, messages

    # Compare the actual document contents.
    reference = documents["node1"]

    text_matches = all(
        document["text"] == reference["text"]
        for document in documents.values()
    )

    formatting_matches = all(
        document["runs"] == reference["runs"]
        for document in documents.values()
    )

    messages.append(
        "[PASS] Text convergence"
        if text_matches
        else "[FAIL] Text divergence detected"
    )

    messages.append(
        "[PASS] Rich-text convergence"
        if formatting_matches
        else "[FAIL] Rich-text divergence detected"
    )

    passed = (
        healthy
        and text_matches
        and formatting_matches
    )

    return passed, messages


def main():
    parser = argparse.ArgumentParser(
        description="Verify SyncWrite cluster health and convergence"
    )

    parser.add_argument(
        "--wait",
        type=int,
        default=30,
        help="Retry window in seconds (default: 30)",
    )

    args = parser.parse_args()

    if args.wait < 0:
        parser.error("--wait must not be negative")

    started = time.monotonic()
    consecutive_passes = 0
    attempt = 0

    print("=" * 56)
    print("SYNCWRITE - DISTRIBUTED BACKEND VERIFICATION")
    print("=" * 56)

    while True:
        attempt += 1

        print(f"\nVerification attempt {attempt}")

        passed, messages = inspect_cluster()

        for message in messages:
            print(message)

        if passed:
            consecutive_passes += 1
        else:
            consecutive_passes = 0

        if consecutive_passes >= 2:
            elapsed = time.monotonic() - started

            print("\n" + "=" * 56)
            print("RESULT: PASS")
            print("All five replicas are healthy and converged.")
            print(f"Verification time: {elapsed:.2f} seconds")
            print("=" * 56)

            return 0

        if time.monotonic() - started >= args.wait:
            print("\nRESULT: FAIL")
            print(
                "Cluster did not pass two consecutive "
                "verification rounds within the retry window."
            )

            return 1

        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())