#!/bin/sh
# Apply tc netem egress delay (simulated region latency) on replica nodes,
# then start the CRDT service. Requires NET_ADMIN capability.
set -e

if [ "$ROLE" = "replica" ] && [ -n "$NETEM_DELAY" ]; then
    if [ -n "$NETEM_LOSS" ]; then
        tc qdisc replace dev eth0 root netem delay $NETEM_DELAY loss $NETEM_LOSS \
            || echo "netem setup failed (NET_ADMIN missing?)" >&2
    else
        tc qdisc replace dev eth0 root netem delay $NETEM_DELAY \
            || echo "netem setup failed (NET_ADMIN missing?)" >&2
    fi
    tc qdisc show dev eth0 || true
fi

exec python service/app.py
