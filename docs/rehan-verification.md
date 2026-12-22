\# CRDT Core Verification



\*\*Verified by:\*\* Muhammad Rehan (230638)  

\*\*Date:\*\* 22 December 2026  

\*\*Environment:\*\* Windows 11, Python 3.12.10



\## Correctness Testing



\- Initial test suite: 24 passed in 11.53 seconds.

\- Randomized convergence test: passed in 71.97 seconds.

\- Hypothesis configuration: max\_examples=10,000.

\- Total test functions passed: 25.

\- Failed test functions: 0.



\## Offline Merge Benchmark



\- Total offline operations: 100,000.

\- Run 1: 0.646 seconds.

\- Run 2: 0.720 seconds.

\- Average merge time: 0.683 seconds.

\- Target: under 2 seconds.

\- Result: PASS on both runs.



\## Garbage Collection Benchmark



\- Live document size: 100,000 bytes.

\- Tombstones collected: 50,000.

\- Before GC (raw binary): 600,037 bytes.

\- After GC (raw binary): 100,037 bytes.

\- Before GC (compressed): 111,449 bytes.

\- After GC (compressed): 63,915 bytes.

\- Target: persisted metadata below 3× document size.

\- Result: PASS according to the benchmark.



\## Limitations



The raw operation log was 9,877,769 bytes. The compact-state benchmark does not establish low network overhead or equivalent performance for every possible editing workload.



Successful randomized testing provides correctness evidence for the tested histories, not a universal mathematical proof.

