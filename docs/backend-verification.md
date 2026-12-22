# Distributed Backend Verification

Date: 22 December 2026
Subsystem: Distributed backend and infrastructure
Assigned member: Sherdil Khan (230610)
Implementation and experiments performed by: Muhammad Rehan (230638), with AI assistance.

## Verified infrastructure

- Five CRDT replica containers across two simulated regions.
- API gateway, Prometheus and Jaeger.
- All eight containers successfully deployed.
- All six application health endpoints responded.
- Median TCP connection RTT: 109.27 ms.
- Minimum RTT: 57.46 ms.
- Maximum RTT: 136.32 ms.
- Replica restart and gateway failover successfully demonstrated.
- Final text and rich-text formatting convergence verified.

## Backend improvements

1. Added Docker build-context exclusions.
2. Standardized Linux-compatible shell-script line endings.
3. Restored network latency and DNS alias after a network partition.
4. Increased replication worker capacity.
5. Implemented first-successful-peer acknowledgement.
6. Corrected HTTP header forwarding.
7. Improved failure trace extraction.

## Experimental results

Normal workload after optimization:

- Requests: 603
- Errors: 0
- Throughput: 19.86 requests/s
- p50: 340.11 ms
- p99: 462.28 ms
- p99.9: 628.99 ms

Full fault campaign:

- Seven fault types, five repetitions each.
- Total: 35 experiments.
- 50 regular client sessions.
- Nominal regular workload: 20 requests/s.

Fault                  p99 latency (ms)    Error rate
Node kill              4760.49             89.3%
Node pause             4905.23             79.6%
Network partition      4971.80             87.3%
Packet loss            4979.80             83.2%
Latency spike          4925.97             90.6%
CPU pressure           4915.98             88.3%
Traffic spike          4985.46             89.5%

The high-concurrency latency and availability SLOs were not met.
All five replicas nevertheless converged after the campaign.

## Observability evidence

- All six Prometheus application targets reported UP.
- Failure trace ID: 5aa5f1b189e6bf9dc8637f2b6b59749b
- Participating services: gateway, node2, node3, node4, node5.
- Service count: 5.
- Span count: 11.

## Regression testing

25 tests passed in 73.64 seconds.

## Limitations

The traffic-spike aggregate measures regular client requests,
not the total additional spike traffic.

The single-run pilot comparisons are exploratory.

First-peer acknowledgement is not a quorum-based durability
guarantee. The current service uses in-memory document state.

The export files under faults/results/ contain the actual
experimental results, including failures and confidence intervals.

AI-assisted code changes and experiment guidance must be
included in the final AI-use declaration.
