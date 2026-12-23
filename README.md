# SyncWrite

### Offline-First Collaborative Rich-Text Editing Using Sequence CRDTs

SyncWrite is a distributed document editor that allows multiple users to work on the same document, even when their internet connection is unavailable. Each client maintains its own copy of the document and records editing operations locally. When connectivity becomes available again, those operations are exchanged and merged without requiring users to resolve conflicts manually.

The project uses an independently implemented RGA-style sequence Conflict-Free Replicated Data Type (CRDT). Yjs is used only as a reference for performance comparison and is not part of the editing engine.

---
## Application Preview

### Collaborative Document Editor

![SyncWrite Document Editor](docs/screenshots/editor.png)

### Multi-User Collaboration

![Concurrent Collaborative Editing](docs/screenshots/collaboration.png)

### Offline Editing

![Offline Editing](docs/screenshots/offline-editing.png)

### Distributed Replica Monitoring

![Replica Dashboard](docs/screenshots/replica-dashboard.png)

### Prometheus Monitoring

![Prometheus Health Targets](docs/screenshots/prometheus.png)

### Distributed Failure Tracing

![Jaeger Failure Trace](docs/screenshots/jaeger.png)

---

## Project Information

| Field | Details |
|---|---|
| University | Air University, Islamabad |
| Programme | Computer Engineering |
| Course | CE-439 — Cloud and Distributed Computing |
| Project | Complex Engineering Problem (CEP) |
| Selected Topic | Project 5 — Sequence CRDT for Offline Collaborative Editing with Rich Text and Undo |
| Application | SyncWrite |
| Deployment | Docker Compose, five replicas across two simulated regions |

### Team Members

| Name | Registration No. | Assigned Responsibilities |
|---|---|---|
| Muhammad Rehan | 230638 | CRDT algorithm, correctness testing, garbage collection, benchmarks and integration |
| Sherdil Khan | 230610 | Distributed backend, Docker infrastructure, fault injection, observability and replica recovery |
| Ali Hamza | 230666 | Frontend development, offline storage, rich-text editing, undo and browser synchronization |

Implementation, integration and testing involved shared work and AI-assisted development. The contribution history is available in GitHub, and assistance is documented in [AI-use declaration](docs/ai-use.md).

---

## 1. Problem Statement

Centralized collaborative editors depend on continuous communication with a server. When users lose connectivity, simultaneous changes made to the same document may become difficult to reconcile.

The assigned scenario considers 50 users working on a shared document, with some users remaining offline for up to seven days.

The main engineering challenge is to preserve concurrent changes while maintaining a consistent document across all replicas. Keeping historical operations and deleted characters improves merge correctness but increases storage requirements. Removing them prematurely can create inconsistencies when an offline replica reconnects.

SyncWrite investigates this trade-off through sequence CRDTs, logical clocks, operation-based synchronization and causally stable garbage collection.

---

## 2. Project Requirements

### Topic-specific requirements

| Requirement | Target | Recorded Result | Status |
|---|---|---|---|
| Sequence CRDT | Independent implementation | RGA-style Python and TypeScript implementations | Implemented |
| Replica convergence | Identical state after merging concurrent edits | 10,000 generated concurrent histories passed | Passed in tested histories |
| Offline merge | 100,000 operations in under 2 s | 0.646 s and 0.720 s | Passed |
| Post-GC state size | Less than 3x document size | 0.64x compressed; 1.00x raw binary | Passed in core benchmark |
| Rich-text formatting | Concurrent bold and italic operations | Implemented and tested | Passed |
| Per-user undo | Undo without reverting unrelated remote edits | Implemented and tested | Passed |
| Reference comparison | Benchmark against Yjs | Reference benchmark included | Available |
| Offline duration | Up to seven days | Offline editing and reconnection demonstrated | Full-duration test pending |
| Collaborative workload | 50 users | 50 simulated regular client sessions in fault campaign | Tested at backend level |

The merge and garbage collection benchmarks measure the Python CRDT core. They do not represent end-to-end browser synchronization latency.

---

## 3. Main Features

### Collaborative Editing

- Concurrent editing of a shared document.
- Deterministic merging of operations from different replicas.
- Insert and delete operations using permanent character identifiers.
- Duplicate and out-of-order operation handling.
- Automatic synchronization following reconnection.

### Rich-Text Editing

- Bold and italic formatting.
- Formatting stored as CRDT operations.
- Deterministic resolution of concurrent formatting changes.
- Rich-text preview and document export.
- Local undo history.

### Offline Support

- Local editing without an active backend connection.
- IndexedDB storage for document operations and undo history.
- Service worker caching for offline application access.
- Restoration of document state after browser reload.
- Synchronization of pending operations after reconnection.

### Distributed Backend

- Five independent server replicas.
- Two simulated network regions.
- API gateway with replica failover.
- Peer-to-peer gossip replication.
- Replica recovery following restart.
- Incremental browser synchronization.

### Monitoring

- Prometheus metrics.
- Jaeger distributed traces.
- Structured application logs.
- Replica health and convergence dashboard.
- Automated cluster verification.

---

## 4. System Architecture

The system separates browser-side editing from distributed server-side replication.

Browser clients can generate operations without contacting the backend. When connected, they exchange operations through the API gateway. Server replicas propagate changes through gossip until the available replicas converge.

```mermaid
flowchart TB
    A["Browser Client A<br/>Local CRDT + IndexedDB"]
    B["Browser Client B<br/>Local CRDT + IndexedDB"]
    C["Other Browser Clients<br/>Local CRDT + IndexedDB"]

    A <--> UI
    B <--> UI
    C <--> UI

    UI["Nginx / React Frontend<br/>Port 8088"]
    UI <--> GW["API Gateway<br/>Port 8080"]

    subgraph RA["Simulated Region A"]
        N1["Replica 1"]
        N2["Replica 2"]
        N3["Replica 3"]
    end

    subgraph RB["Simulated Region B"]
        N4["Replica 4"]
        N5["Replica 5"]
    end

    GW --> N1
    GW --> N2
    GW --> N3
    GW --> N4
    GW --> N5

    N1 <--> N2
    N2 <--> N3
    N3 <--> N4
    N4 <--> N5
    N5 <--> N1

    GW -. Metrics .-> P["Prometheus"]
    GW -. Traces .-> J["Jaeger"]
    N2 -. Metrics .-> P
    N4 -. Metrics .-> P
    N3 -. Traces .-> J
    N5 -. Traces .-> J
```

The replica links illustrate gossip communication. In the actual backend configuration, each replica communicates with its configured peers.

### Deployment Components

| Component | Quantity | Purpose |
|---|---:|---|
| CRDT replicas | 5 | Maintain and merge document operations |
| API gateway | 1 | Forward requests and handle replica failover |
| Frontend | 1 | Browser-based document editing |
| Prometheus | 1 | Metrics collection |
| Jaeger | 1 | Distributed tracing |
| Total | 9 | Complete editor deployment |

### Simulated Regions

| Region | Replicas | Injected Egress Delay |
|---|---|---|
| Region A | Node 1, Node 2, Node 3 | 40 ms +/- 10 ms |
| Region B | Node 4, Node 5 | 70 ms +/- 15 ms |

Network latency is introduced using Linux `tc netem`.

The measured median TCP connection round-trip time between regions was 109.27 ms.

All containers run locally. The regions represent simulated cloud regions rather than physically separated data centres.

---

## 5. CRDT Design

### 5.1 Sequence Representation

The document is represented as a sequence of character nodes using an RGA-style structure.

Each inserted character has:

- A unique operation identifier.
- A Lamport logical timestamp.
- A replica identifier.
- A reference to its preceding character.
- Deletion state.
- Formatting attributes.

An operation identifier follows the structure:

```text
(lamport_clock, replica_id)
```

For example:

```text
(1, "user-A")
(2, "user-A")
(1, "user-B")
```

The origin relationship determines where a character belongs in the document. Concurrent insertions are ordered deterministically using their identifiers.

This allows replicas with the same operation set to construct the same document, regardless of the order in which operations arrive.

### 5.2 Logical Clocks

Lamport clocks are used instead of physical system time.

A replica advances its logical clock when generating operations and incorporates clocks received from other replicas.

As a result, ordinary system clock differences do not determine the final document order.

The synchronization protocol also validates incoming clocks and rejects excessive clock values or invalid clock advancement.

### 5.3 Deletions and Formatting

Deletion is represented using tombstones. A deleted character becomes invisible while its historical identifier remains available for resolving references.

Formatting is represented using last-writer-wins registers for individual character attributes.

The supported formatting marks are:

- Bold
- Italic

Concurrent formatting operations are resolved using logical operation identifiers rather than wall-clock timestamps.

### 5.4 Per-User Undo

Undo is implemented by generating compensating CRDT operations instead of restoring an entire previous document.

This prevents a user's undo action from replacing unrelated changes made by another user.

The Python core supports undo after tombstone collection by reinserting deleted content with fresh identifiers where necessary.

The browser editor maintains its own undo history and preserves it across local storage restoration.

### 5.5 Garbage Collection

Keeping every deleted character indefinitely increases storage overhead.

The Python core uses version vectors to identify causally stable tombstones. A tombstone is collected only when the required stability, local-dominance and origin-tree conditions are satisfied.

An offline member can delay garbage collection by preventing the required acknowledgement condition from being established.

The implementation therefore prioritizes merge correctness over immediate storage reclamation.

The browser editor currently retains its operation history to support offline synchronization and undo. Garbage collection is disabled in editor mode.

---

## 6. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| User interface | HTML, CSS |
| Browser CRDT | Independently implemented TypeScript RGA |
| Offline database | IndexedDB |
| Offline application caching | Service Worker |
| Backend | Python 3.12 |
| Server CRDT | Independently implemented Python RGA |
| Communication | HTTP/JSON and gossip replication |
| Logical ordering | Lamport clocks |
| Causal tracking | Version vectors |
| Deployment | Docker and Docker Compose |
| Reverse proxy | Nginx |
| Network simulation | Linux tc netem |
| Metrics | Prometheus |
| Distributed tracing | OpenTelemetry and Jaeger |
| Property-based testing | Hypothesis |
| Python testing | pytest |
| Frontend testing | Node.js test runner |
| Formal modelling | TLA+ / TLC |
| Version control | Git and GitHub |
| Reference implementation | Yjs, benchmark only |

---

## 7. Project Structure

```text
CLOUD-CEP-CRDT/
|
|-- crdt/
|   |-- sequence.py
|   |-- codec.py
|
|-- service/
|   |-- app.py
|   |-- sync_protocol.py
|
|-- frontend/
|   |-- src/
|   |   |-- App.tsx
|   |   |-- App.css
|   |   |-- ReplicaDashboard.tsx
|   |   |-- crdt.ts
|   |   |-- undo.ts
|   |   |-- storage.ts
|   |   |-- sync.ts
|   |   |-- main.tsx
|   |
|   |-- tests/
|   |-- scripts/
|   |-- Dockerfile
|   |-- nginx.conf
|   |-- package.json
|
|-- infra/
|   |-- Dockerfile
|   |-- entrypoint.sh
|   |-- prometheus.yml
|
|-- benchmarks/
|   |-- bench_merge.py
|   |-- bench_gc.py
|   |-- reference/
|
|-- faults/
|   |-- campaign.py
|   |-- loadgen.py
|   |-- stats.py
|   |-- find_trace.py
|   |-- results/
|
|-- scripts/
|   |-- local_cluster.py
|   |-- verify_cluster.py
|
|-- spec/
|   |-- CRDT.tla
|   |-- CRDT.cfg
|
|-- tests/
|-- docs/
|-- report/
|-- slides/
|
|-- docker-compose.yml
|-- docker-compose.editor.yml
|-- requirements.txt
|-- requirements-dev.txt
|-- README.md
```

---

## 8. Installation and Deployment

### 8.1 Prerequisites

The complete Docker deployment requires:

- Git
- Docker Desktop
- Docker Compose
- WSL 2 on Windows
- A modern web browser

For running development tools, tests and benchmarks outside Docker, install:

- Python 3.12
- Node.js 24
- npm

### 8.2 Clone the Repository

```bash
git clone https://github.com/M-Rehan-050/CLOUD-CEP-CRDT.git
cd CLOUD-CEP-CRDT
```

### 8.3 Start the Complete Editor

Run the following command from the repository root:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml up -d --build
```

Check the running containers:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml ps
```

Open the application:

```text
http://localhost:8088
```

Docker builds the backend and frontend automatically. Local Python and npm installations are not necessary for this deployment.

### 8.4 Service Endpoints

| Service | Local Address |
|---|---|
| SyncWrite editor | http://localhost:8088 |
| API gateway | http://localhost:8080 |
| Node 1 | http://localhost:8001 |
| Node 2 | http://localhost:8002 |
| Node 3 | http://localhost:8003 |
| Node 4 | http://localhost:8004 |
| Node 5 | http://localhost:8005 |
| Prometheus | http://localhost:9090 |
| Jaeger | http://localhost:16686 |

### 8.5 Backend-Only Experimental Mode

The base Compose configuration runs the distributed backend without the editor-specific override.

```bash
docker compose up -d --build
```

This mode is intended for the original backend load generator, `/edit` experiments and fault campaign.

The complete editor uses `/sync` operation exchange. The two configurations should not be treated as identical experimental workloads.

### 8.6 Stop the Application

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml stop
```

To remove the containers and network:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml down
```

Server-side document state is held in memory. Stopping or removing the entire cluster may result in loss of server-side state, although browser copies can retain their locally stored operations.

---

## 9. Demonstration Guide

### Experiment A: Online Collaboration

1. Start the complete Docker environment.
2. Open the editor in a normal browser window.
3. Open the same address in a separate browser profile or incognito window.
4. Enter text from both clients.
5. Apply formatting to selected text.
6. Wait for synchronization.
7. Check that the clients display the same merged document.

### Experiment B: Offline Collaboration

1. Open two independent browser clients.
2. Allow the initial document synchronization to complete.
3. Disable synchronization on one client.
4. Make different changes on both clients.
5. Re-enable synchronization.
6. Observe the merged document.
7. Compare the text and formatting across both clients.

To verify actual offline application loading, use the production deployment and ensure the service worker has been activated before disconnecting the application.

### Experiment C: Gateway Failure

Stop the gateway while the editor is running:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml stop gateway
```

Continue editing in the browser while the gateway is unavailable.

Restore the gateway:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml start gateway
```

The browser clients synchronize their retained operations when communication is restored.

### Experiment D: Replica Failure and Recovery

Stop one replica:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml stop node1
```

Continue editing the document and observe the cluster dashboard.

Restart the replica:

```bash
docker compose -f docker-compose.yml -f docker-compose.editor.yml start node1
```

Verify that the recovered replica eventually matches the remaining replicas.

### Automated Cluster Verification

With Python dependencies installed:

```bash
python scripts/verify_cluster.py --wait 60
```

The verification script checks gateway availability, replica availability, replica identity, document text convergence and rich-text convergence.

---

## 10. Testing and Correctness

### 10.1 Python Test Environment

On Windows PowerShell:

```powershell
python -m venv .venv

.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
```

Run the complete Python test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Recorded final result:

```text
47 passed in 84.70s
```

### 10.2 Frontend Tests

```bash
cd frontend
npm ci
node --test tests/*.test.ts
npm run lint
npm run build
cd ..
```

Recorded results:

```text
30 tests passed
0 tests failed
Lint completed successfully
Production build completed successfully
Service worker generated successfully
```

The frontend tests cover:

- Local and concurrent insertions.
- Duplicate and out-of-order operations.
- Deletion synchronization.
- Rich-text formatting.
- Local undo.
- Preservation of remote edits.
- Undo history restoration.
- Invalid logical clock rejection.
- Missing dependency handling.
- IndexedDB recovery.
- Synchronization cancellation.
- Incremental operation exchange.

### 10.3 Property-Based Convergence Testing

The Hypothesis test generates 10,000 random concurrent histories.

```powershell
.\.venv\Scripts\python.exe -m pytest tests -v -k "convergence_under"
```

The test passed during the independent verification run.

This provides strong empirical evidence of convergence under the generated scenarios. It is not an exhaustive proof of every possible execution.

### 10.4 Formal Verification

The repository contains a TLA+ model of the core sequence CRDT, operation delivery and garbage collection.

The previously recorded TLC results are:

| Metric | Recorded Value |
|---|---:|
| States generated | 3,192,041 |
| Distinct states | 1,660,325 |
| State depth | 27 |
| Errors | 0 |

The model checks include:

- Type correctness.
- Garbage collection safety.
- Convergence.
- Quiescent convergence.

Removing the local-dominance condition from garbage collection produced a safety counterexample in the recorded model-checking experiment.

The model is limited to its specified abstraction and does not formally verify the complete React application or deployed HTTP system.

See [Formal specification and model-checking results](spec/README.md).

---

## 11. Performance Benchmarks

### 11.1 Offline Operation Merge

Run:

```powershell
.\.venv\Scripts\python.exe benchmarks/bench_merge.py
```

| Measurement | Run 1 | Run 2 |
|---|---:|---:|
| Operations | 100,000 | 100,000 |
| Generation time | 0.588 s | 0.593 s |
| Merge time | 0.646 s | 0.720 s |
| Required merge time | < 2.0 s | < 2.0 s |
| Result | PASS | PASS |

The benchmark measures the application of offline operations to a fresh Python CRDT replica.

The raw operation log was approximately 9.88 MB for a 100,000-byte document. This demonstrates why historical operation retention and compaction must be considered separately from document size.

### 11.2 Garbage Collection

Run:

```powershell
.\.venv\Scripts\python.exe benchmarks/bench_gc.py
```

| Measurement | Result |
|---|---:|
| Live document size | 100,000 bytes |
| Tombstones collected | 50,000 |
| Compressed state before GC | 111,449 bytes |
| Compressed state after GC | 63,915 bytes |
| Raw binary state before GC | 600,037 bytes |
| Raw binary state after GC | 100,037 bytes |
| Compressed state ratio after GC | 0.64x |
| Raw binary state ratio after GC | 1.00x |
| Target | < 3x document size |
| Result | PASS |

The measurements refer to serialized core CRDT state, not database consumption or browser storage.

### 11.3 Yjs Reference Benchmark

The reference benchmark uses Yjs 13.6.33.

```bash
cd benchmarks/reference
npm ci
node bench.mjs
cd ../..
```

| Implementation | Previously Recorded Merge Time |
|---|---:|
| SyncWrite Python CRDT | Approximately 0.68 s |
| Yjs reference | Approximately 1.5 ms |

Both implementations meet the two-second target in their recorded benchmarks.

Yjs is considerably faster in the reference experiment. However, the measurements involve different runtimes and internal representations and should not be interpreted as a complete product-level comparison.

Yjs is not used by the SyncWrite editing engine.

---

## 12. Network and Replication Experiments

### 12.1 Simulated Network Latency

| Measurement | Result |
|---|---:|
| Median TCP connection RTT | 109.27 ms |
| Minimum TCP connection RTT | 57.46 ms |
| Maximum TCP connection RTT | 136.32 ms |
| Mean HTTP health request latency | 227.55 ms |

TCP connection measurements and complete HTTP request measurements are reported separately.

### 12.2 Replica Recovery

The automated backend verification experiment stopped Node 5 while the remaining replicas continued operating.

An additional edit was submitted through the gateway. After Node 5 restarted, all five replicas recovered to the same document.

| Measurement | Result |
|---|---|
| Initial document size | 30 characters |
| Replica 5 outage detected | Yes |
| Gateway accepted an edit during outage | Yes |
| Document size after recovery | 31 characters |
| Available replicas after recovery | 5 |
| Text convergence | Passed |
| Rich-text convergence | Passed |

### 12.3 Browser Collaboration

During the editor integration experiments:

- Two independent browser clients edited concurrently.
- Both clients continued editing during a gateway outage.
- Pending operations were synchronized after gateway recovery.
- A server replica was stopped and restarted.

One recorded convergence check produced:

| Replica | Characters | Operations |
|---|---:|---:|
| Node 1 | 121 | 645 |
| Node 2 | 121 | 645 |
| Node 3 | 121 | 645 |
| Node 4 | 121 | 645 |
| Node 5 | 121 | 645 |

Number of unique document texts: 1.

Number of unique rich-text representations: 1.

### 12.4 Incremental Synchronization

The original synchronization implementation exchanged the entire operation history repeatedly.

The revised implementation uses operation identifiers to determine which operations are already known and which operations are missing.

The recorded experiment produced:

| Measurement | Result |
|---|---:|
| Initial operations received | 857 |
| Known operation identifiers | 857 |
| Previously known operations received again | 0 |
| Missing operation identifiers | 0 |
| Synchronization successful | True |

This eliminates redundant operation payloads in the tested synchronization round.

Operation inventories and document metadata are still exchanged, so this result does not imply zero network traffic.

---

## 13. Service-Level Objectives

The following service objectives were derived from the assigned workload and documented design assumptions.

| Metric | Normal Operation Target | Fault/Spike Target |
|---|---:|---:|
| p50 latency | <= 200 ms | <= 400 ms |
| p99 latency | <= 600 ms | <= 1,500 ms |
| p99.9 latency | <= 1,500 ms | <= 3,000 ms |
| Throughput | >= 20 edits/s | >= 200 edits/s under spike |
| Availability | 99.5% | >= 98% during a single-node fault |
| Merge of 100k operations | < 2 s | Not applicable |
| Post-GC state ratio | < 3x | Not applicable |

### Monthly Error Budget

For a 30-day month:

```text
Total minutes = 30 x 24 x 60
              = 43,200 minutes

Availability error budget = 43,200 x 0.005
                          = 216 minutes
```

The error budget is 216 minutes of full-unavailability equivalent per month, assuming a uniform request rate.

This is a design objective rather than a measured 30-day availability result.

### Normal Workload Results

The recorded workload following backend optimization produced:

| Metric | Measured Result | Assessment |
|---|---:|---|
| Requests | 603 | Recorded |
| Failed requests | 0 | Passed for this run |
| Throughput | 19.86 requests/s | Slightly below target |
| p50 | 340.11 ms | Target not met |
| p99 | 462.28 ms | Target met |
| p99.9 | 628.99 ms | Target met |

The short experiment does not establish monthly availability or long-term durability.

---

## 14. Fault-Injection Campaign

The distributed backend was subjected to seven different fault types, with five repetitions per fault.

A total of 35 fault experiments were completed using 50 regular simulated client sessions and a nominal regular workload of 20 requests per second.

### Recorded Fault-Window Results

| Fault | Mean Run p99 (ms) | Mean Error Rate |
|---|---:|---:|
| Node kill | 4,760.49 | 89.3% |
| Node pause | 4,905.23 | 79.6% |
| Network partition | 4,971.80 | 87.3% |
| Packet loss | 4,979.80 | 83.2% |
| Latency spike | 4,925.97 | 90.6% |
| CPU pressure | 4,915.98 | 88.3% |
| Traffic spike | 4,985.46 | 89.5% |

The values above summarize the recorded fault-window results. Full percentile measurements and 95% confidence intervals are retained in the campaign JSON.

The latency and availability objectives were not met during these fault experiments.

Although the service experienced substantial request failures and elevated tail latency, all five replicas eventually converged after the campaign.

### Observed Bottlenecks

- HTTP request timeout and retry behaviour.
- Replication and gossip overhead.
- Python thread scheduling and shared-state contention.
- Document reconstruction and serialization.
- Resource contention in a single-laptop deployment.

These are explanations consistent with the implementation and observations; their individual effects have not been isolated by profiling.

### Reproducing the Campaign

Use the backend-only configuration:

```bash
docker compose up -d --build
python faults/campaign.py --runs 5 --rate 20 --concurrency 50
```

The campaign injects disruptive faults into the local experimental containers. Run it separately from a live editor demonstration.

Recorded results:

- [Full fault campaign](faults/results/campaign.json)
- [Backend verification notes](docs/backend-verification.md)
- [Replica recovery experiment](docs/backend-health-experiment.md)

---

## 15. Observability

Prometheus collects metrics from the five server replicas and API gateway.

Jaeger collects distributed traces generated through OpenTelemetry.

During verification, all six application metrics targets were reported as UP.

A recorded failure trace contained:

| Measurement | Result |
|---|---|
| Trace ID | 5aa5f1b189e6bf9dc8637f2b6b59749b |
| Participating services | Gateway, Node 2, Node 3, Node 4, Node 5 |
| Service count | 5 |
| Span count | 11 |

The trace satisfies the requirement for a failure trace involving at least three services.

See [Recorded failure trace](faults/results/failure_trace.json).

---

## 16. Capacity and Storage Trade-offs

For 50 users generating an assumed average of 0.4 edits per second:

```text
Steady arrival rate = 50 x 0.4
                    = 20 edits/s
```

Using Little's law and an assumed mean response time of 0.2 seconds:

```text
L = arrival rate x response time
  = 20 x 0.2
  = 4 concurrent requests
```

For a twenty-fold traffic spike:

```text
Offered arrival rate = 400 edits/s
```

At an assumed average response time of 0.4 seconds:

```text
L = 400 x 0.4
  = 160 concurrent requests
```

The measured normal-workload throughput was close to the steady-state estimate. However, the fault experiments showed that the higher-load system did not achieve the required service quality.

A continuously active offline user generating 0.4 edits per second over seven days could produce approximately 241,920 operations.

This exceeds the current synchronization protocol's 200,000-operation batch limit. Batching, paginated operation inventories and a more complete retention policy would be required to support that workload reliably.

The detailed capacity assumptions are available in [Sizing analysis](docs/sizing.md).

---

## 17. Cost Analysis

The experimental environment was deployed using local Docker containers without paid cloud instances.

| Item | Direct Recorded Spend |
|---|---:|
| Cloud virtual machines | USD 0.00 |
| Managed cloud services | USD 0.00 |
| Additional paid software | USD 0.00 |
| Total direct expenditure | USD 0.00 |
| Project cost ceiling | USD 40.00 |

Electricity and existing hardware still have economic costs.

Using an assumed laptop power consumption of 65 W, an electricity price of USD 0.15/kWh and the measured normal-workload throughput of 19.86 requests/s:

```text
Time for one million requests = 1,000,000 / 19.86
                              = approximately 13.99 hours

Estimated energy consumption = 0.065 x 13.99
                             = approximately 0.91 kWh

Estimated electricity cost   = 0.91 x 0.15
                             = approximately USD 0.14
```

This is an estimate based on assumed power consumption rather than a direct electricity meter measurement.

Additional cost estimates and cloud-equivalent comparisons are available in [Cost analysis](docs/cost.md).

---

## 18. Failure Model and Limitations

The prototype is designed to handle temporary network disconnections, duplicate messages, delayed operations, out-of-order delivery and individual replica failures.

It does not provide unrestricted fault tolerance.

Current limitations include:

- The single gateway is a temporary connectivity bottleneck, although browsers can continue editing locally.
- Server document state is maintained in memory rather than a durable database.
- Peer acknowledgement is not a durable quorum guarantee.
- A simultaneous loss of all server replicas can lose server-side state.
- Full seven-day offline endurance has not been experimentally validated.
- Garbage collection is available in the Python core but disabled in editor mode.
- Large operation inventories introduce communication and storage overhead.
- The browser synchronization protocol has finite operation and clock limits.
- The high-concurrency fault-window latency and availability objectives were not met.
- Authentication, authorization, tenant isolation and production security are outside the current prototype scope.
- Document deletion does not guarantee permanent erasure from historical CRDT operations.
- Document title and workspace metadata are not fully collaborative CRDT fields.

The deployment is intended for local academic experimentation rather than public production use.

See [Failure model](docs/failure-model.md).

---

## 19. Ethical and Environmental Considerations

A collaborative editor may retain sensitive information in its operation history even after users delete it from the visible document.

Tombstone retention, recovery logs and offline persistence therefore create privacy and data-retention concerns. A production implementation would require access controls, encryption, explicit retention policies and a mechanism for handling permanent deletion requests.

The current experimental deployment is restricted to local use. Real confidential documents should not be stored in it.

From an environmental perspective, unnecessary replication, repeated full-history transfers and always-on infrastructure increase energy consumption. Incremental synchronization and safe state compaction can reduce these costs.

Users are harmed if edits are lost, if historical private text is exposed, or if the editor becomes unavailable during important work. These concerns must be considered separately from whether the CRDT algorithm converges.

---

## 20. Project Requirement Traceability

| Mandatory CEP Requirement | Evidence |
|---|---|
| Five nodes and two simulated regions | Docker Compose, netem measurements |
| Written failure model | docs/failure-model.md |
| Numeric SLOs and error budget | docs/slos.md |
| Capacity estimation | docs/sizing.md |
| Correctness testing | Hypothesis suite and TLA+ model |
| Six or more fault types, five repetitions | faults/results/campaign.json |
| Percentiles and 95% confidence intervals | Campaign JSON and statistical analysis |
| Metrics, logs and distributed tracing | Prometheus, structured logs, Jaeger |
| Failure trace crossing at least three services | faults/results/failure_trace.json |
| Budget below USD 40 | docs/cost.md |
| AI-use disclosure | docs/ai-use.md |

The existence of an experimental result does not necessarily mean that its target was achieved. Failed SLOs and untested workload limits are retained in the evaluation rather than omitted.

---

## 21. Project Documentation

### Design and Requirements

- [Failure Model](docs/failure-model.md)
- [Service-Level Objectives](docs/slos.md)
- [Capacity and Storage Sizing](docs/sizing.md)
- [Cost Analysis](docs/cost.md)
- [References](docs/citations.md)
- [AI-use Declaration](docs/ai-use.md)

### Experimental Evidence

- [CRDT Core Verification](docs/rehan-verification.md)
- [Backend Verification](docs/backend-verification.md)
- [Backend Health and Recovery Experiment](docs/backend-health-experiment.md)
- [Frontend Verification](docs/frontend-verification.md)
- [Incremental Synchronization Verification](docs/incremental-sync-verification.md)
- [Cluster Verification](docs/backend-cluster-verification.txt)
- [Editor Cluster Evidence](docs/editor-cluster-verification.json)
- [Fault Campaign Results](faults/results/campaign.json)
- [Failure Trace](faults/results/failure_trace.json)

### Academic Deliverables

- [Formal Specification](spec/README.md)
- [Project Report Source](report/report.md)
- [Project Presentation Source](slides/slides.md)
- [Contribution Guidelines](CONTRIBUTING.md)

---

## 22. Future Improvements

The next development priorities would be:

1. Durable operation logging and persistent server snapshots.
2. Multiple gateways with load-balanced failover.
3. Batched synchronization for long offline histories.
4. Compact causal summaries instead of complete operation identifier inventories.
5. Safe browser-aware garbage collection.
6. Authentication and access control.
7. Reduced document serialization and better replication scheduling.
8. Further profiling under network partitions and traffic spikes.
9. Seven-day offline endurance and large-document stress testing.
10. Deployment across physically independent cloud regions.

---

## 23. Conclusion

SyncWrite demonstrates how a sequence CRDT can support collaborative document editing without requiring continuous server connectivity.

The independent CRDT implementation met the specified core merge-time and post-garbage-collection state-size targets in the recorded benchmarks. Property-based testing, the formal model, browser tests and distributed recovery experiments provide evidence of the system's correctness within their respective scopes.

The fault campaign also revealed practical limitations in latency, request availability and resource contention. These results show that convergence alone is not sufficient to guarantee a reliable production editing service.

The project provides a working experimental platform for studying offline editing, logical ordering, distributed replication and the trade-off between retaining historical operations and controlling storage costs.

---

### Air University, Islamabad

**CE-439 — Cloud and Distributed Computing**

Muhammad Rehan (230638) |
Sherdil Khan (230610) |
Ali Hamza (230666)