# Cost report

Brief requirement: the whole test environment must run for **under USD 40
total** (free tiers, student credits, or local Kubernetes with kind/k3d), and we
must report actual spend and **cost per 1 million requests**.

## Actual spend

| Item | Cost |
|---|---|
| Development and test environment (5 Python processes + gateway + Prometheus + Jaeger via Docker Compose on team laptops; local cluster script for machines without Docker) | **USD 0.00** |
| Software: Python 3.12, Node 24 (Yjs reference benchmark only), Docker Desktop / kind, Prometheus, Jaeger, Grafana-free OSS | **USD 0.00** |
| Cloud VMs / managed services | **USD 0.00** (none used) |
| **Total spend** | **USD 0.00** (ceiling USD 40; headroom USD 40) |

No free-tier or student-credit services were consumed. The environment is fully
reproducible with `docker compose up --build` on any machine with Docker.

## Cost per 1 million requests

Two views: the marginal electricity cost of running on the team's laptop, and a
cloud-equivalent on-demand estimate for comparison (prices are public list
prices for small instances, e.g. AWS `t3.medium` on-demand ≈ USD 0.0416/h per
instance in `us-east-1`, 2 vCPU / 4 GB; checked Dec 2025 — adjust if pricing
changes).

### 1. Local (actual)

- Laptop package power under load ≈ 65 W (CPU + memory + display share).
- Local measured throughput ≈ 50 req/s (closed-loop, 10 sessions; see
  `docs/sizing.md`). Time for 1 M requests = 1,000,000 / 50 = 20,000 s = 5.56 h.
- Energy = 65 W × 5.56 h = 0.361 kWh. At USD 0.15/kWh (Pakistan residential
  slab ≈ PKR 40–55/kWh ≈ USD 0.14–0.20/kWh) → **≈ USD 0.05 per 1M requests**.
- The campaign itself (7 faults × 5 runs × ~18 s ≈ 10.5 min of load at 30–50
  req/s ≈ 25k requests) consumes ≈ 0.01 kWh ≈ **USD 0.002**.

### 2. Cloud-equivalent (if deployed on VMs)

A 5-replica + gateway deployment on 3 × `t3.medium` (packing 2 replicas per VM)
plus 1 × `t3.small` for Prometheus/Jaeger ≈ 3 × 0.0416 + 0.0208 = **USD 0.1456/h**.

- At 50 req/s sustained: 5.56 h per 1M requests → **USD 0.81 per 1M requests**.
- At the spike rate of 200 req/s sustained: 1.39 h → **USD 0.20 per 1M requests**.
- Monthly (30 days, always-on, 50 req/s capacity): 720 h × 0.1456 = **USD 104.8/month**
  — exceeds the USD 40 ceiling, which is why the evidence environment is local
  Docker/kind rather than always-on cloud VMs.
- Serverless/consumption alternative (not used): 1M requests × ~50 ms CPU at
  typical FaaS pricing (~USD 0.00001667/GB-s × 0.5 GB) ≈ USD 0.42 + request fees
  ≈ USD 0.62; still under USD 1 per 1M requests but would add managed-service
  complexity and egress cost.

## Cost drivers and how they scale

| Driver | Effect | Mitigation |
|---|---|---|
| Full-document response on each edit | 100 kB × 200 edits/s = 20 MB/s gateway egress; dominates cloud egress cost | Return deltas + runs, not whole document |
| Full-mesh gossip | 5 × 4 = 20 push streams; 80 idle heartbeat req/s | Push only on change + version-vector pull on reconnect |
| Op log retention while a member is offline 7 days | up to ~29 MB per offline user (see sizing) | Snapshot + GC once member acks; cap offline retention policy |
| Observability stack | Prometheus + Jaeger containers are idle-cost in compose | Use remote-write/OTLP to a shared collector in production |
| Always-on replicas | 24×7 VM hours dominate cloud cost | Local kind/k3d for evidence (actual spend USD 0) or autoscale to zero |

## Bottom line

- Actual total spend: **USD 0.00** (budget USD 40, 100 % headroom).
- Cost per 1M requests: **≈ USD 0.05 marginal electricity locally**; **≈ USD 0.2–0.8
  cloud-equivalent on small VMs** depending on utilisation, i.e. well under
  USD 1 per 1M requests.
