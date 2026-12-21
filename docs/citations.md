# References / citations

Papers and documentation cited by the design, implementation, and report.

1. **Roh, H.-G., Jeon, M., Kim, J.-S., Lee, J. (2011).** "Replicated Data Types for
   Collaborative Editing." *Proceedings of the 2011 ACM Symposium on Applied
   Computing (SAC)*, pp. 213–218. — RGA (Replicated Growable Array), the origin
   of the id + origin-tree design used in `crdt/sequence.py`.
2. **Shapiro, M., Preguiça, N., Baquero, C., Zawirski, M. (2011).** "Conflict-free
   Replicated Data Types." *SSS 2011*, LNCS 6976, pp. 386–400. — CRDT
   definitions, strong eventual consistency, state-based vs op-based merge.
3. **Shapiro, M., Preguiça, N., Baquero, C., Zawirski, M. (2011).** "A
   comprehensive study of Convergent and Commutative Replicated Data Types."
   INRIA Research Report RR-7506. — Causal stability and garbage collection of
   tombstones (basis for version-vector stability in `Replica.gc`).
4. **Lamport, L. (1978).** "Time, Clocks, and the Ordering of Events in a
   Distributed System." *Communications of the ACM*, 21(7), pp. 558–565. —
   Logical clocks; we use Lamport clocks only, never wall clocks.
5. **Kleppmann, M., Beresford, A. R. (2017).** "A Conflict-Free Replicated JSON
   Datatype." *IEEE Transactions on Parallel and Distributed Systems*, 28(10),
   pp. 2733–2747. — LWW register semantics for per-character attributes and
   undo/redo considerations.
6. **Kleppmann, M. (2019).** "Interleaving anomalies in collaborative text
   editors." *PaPoC 2019*. — Why origin-tree sibling ordering matters; our
   descending `(lamport, replica_id)` ordering avoids the anomalies described.
7. **Jahns, K. (2016–).** *Yjs: A CRDT framework for collaborative editing.*
   <https://github.com/yjs/yjs> (Yjs 13.6.33 used in `benchmarks/reference/`
   **as a reference benchmark only**, never imported by `crdt/`). — Reference
   merge time and metadata comparison.
8. **Little, J. D. C. (1961).** "A Proof for the Queuing Formula: L = λW."
   *Operations Research*, 9(3), pp. 383–387. — Back-of-envelope sizing.
9. **Erlang, A. K. (1917).** "Solution of some problems in the theory of
   probabilities of significance in telephone traffic." *Post Office Electrical
   Engineers Journal*. — M/M/c queueing model used in `docs/sizing.md`.
10. **Kingsbury, K., Alvaro, P. (2020).** "Elle: Inferring Isolation Anomalies
    from Experimental Observations." *PVLDB 14(3)*; and **Porcupine**
    linearizability checker (<https://github.com/anishathalye/porcupine>). —
    Considered for correctness evidence; this project uses property-based
    testing (10,000 Hypothesis histories) as its primary evidence, as allowed
    by the brief.
11. **CockroachDB (2021).** "How CockroachDB does distributed, atomic schema
    changes" / CRDT tombstone GC discussions; **Yjs docs** on GC. — Practical
    context for tombstone GC and offline-member blocking.
12. **Prometheus documentation** (<https://prometheus.io/docs/>), **OpenTelemetry
    Python SDK** (<https://opentelemetry.io/docs/languages/python/>), **Jaeger**
    (<https://www.jaegertracing.io/docs/>). — Observability stack.
13. **Docker Compose / Linux `tc-netem` documentation**
    (<https://man7.org/linux/man-pages/man8/tc-netem.8.html>). — Simulated
    region latency (40 ms ± 10 ms and 70 ms ± 15 ms egress; cross-region RTT
    ≈ 110 ms ± 18 ms).
14. **AWS EC2 On-Demand pricing** (<https://aws.amazon.com/ec2/pricing/on-demand/>).
    — `t3.medium` / `t3.small` list prices used in the cloud-equivalent cost
    estimate; accessed Dec 2025.
15. **Backblaze** (if referenced for durability comparisons) — not used directly
    in Topic 5; listed only for completeness of the course's citation style.

## How each citation maps to the deliverable

| Deliverable | Citations |
|---|---|
| RGA sequence CRDT + marks + undo | 1, 2, 4, 5, 6 |
| Tombstone GC / metadata budget | 3, 11 |
| Property-based convergence test | 2, 3, 10 |
| Yjs reference benchmark | 7 |
| Sizing (Little's law / M/M/c) | 8, 9 |
| Cluster netem RTT | 13 |
| Observability | 12 |
| Cost ceiling | 14 |
