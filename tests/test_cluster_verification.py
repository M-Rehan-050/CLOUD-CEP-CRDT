from scripts.verify_cluster import (
    inspect_cluster,
    GATEWAY,
    REPLICAS,
)


def make_cluster():
    responses = {
        f"{GATEWAY}/healthz": {
            "ok": True,
            "node": "gateway",
        }
    }

    for name, url in REPLICAS.items():
        responses[f"{url}/healthz"] = {
            "ok": True,
            "node": name,
        }

        responses[f"{url}/doc"] = {
            "node": name,
            "text": "SyncWrite",
            "runs": [["SyncWrite", []]],
            "ops": 9,
        }

    return responses


def test_healthy_converged_cluster():
    responses = make_cluster()

    passed, messages = inspect_cluster(
        lambda url: responses[url]
    )

    assert passed
    assert "[PASS] Text convergence" in messages
    assert "[PASS] Rich-text convergence" in messages


def test_text_divergence():
    responses = make_cluster()

    responses[
        f"{REPLICAS['node5']}/doc"
    ]["text"] = "Different document"

    passed, messages = inspect_cluster(
        lambda url: responses[url]
    )

    assert not passed
    assert "[FAIL] Text divergence detected" in messages


def test_formatting_divergence():
    responses = make_cluster()

    responses[
        f"{REPLICAS['node4']}/doc"
    ]["runs"] = [["SyncWrite", ["bold"]]]

    passed, messages = inspect_cluster(
        lambda url: responses[url]
    )

    assert not passed

    assert (
        "[FAIL] Rich-text divergence detected"
        in messages
    )


def test_unavailable_replica():
    responses = make_cluster()

    del responses[
        f"{REPLICAS['node3']}/healthz"
    ]

    passed, messages = inspect_cluster(
        lambda url: responses[url]
    )

    assert not passed

    assert (
        "[FAIL] Not all replicas are available"
        in messages
    )


def test_gateway_failure():
    responses = make_cluster()

    responses[f"{GATEWAY}/healthz"]["ok"] = False

    passed, messages = inspect_cluster(
        lambda url: responses[url]
    )

    assert not passed

    assert any(
        message.startswith("[FAIL] Gateway")
        for message in messages
    )


def test_incorrect_replica_identity():
    responses = make_cluster()

    responses[
        f"{REPLICAS['node2']}/healthz"
    ]["node"] = "node1"

    passed, messages = inspect_cluster(
        lambda url: responses[url]
    )

    assert not passed

    assert any(
        "Unexpected replica identity" in message
        for message in messages
    )