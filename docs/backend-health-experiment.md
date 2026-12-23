\# Automated Backend Health and Convergence Verification



\## Project Information



Project: CLOUD-CEP-CRDT (SyncWrite)

Assigned member: Sherdil Khan (230610)



\## Implemented Improvements



\- Automated gateway health verification.

\- Parallel health checks across five replicas.

\- Text divergence detection.

\- Rich-text run divergence detection.

\- Unavailable replica detection.

\- Incorrect replica identity detection.

\- Retry handling and diagnostic reporting.

\- Two consecutive successful verification rounds.

\- Automated exit codes for monitoring and CI integration.



\## Automated Testing



New verification tests: 6 passed.

Complete backend regression suite: 31 passed.

Regression suite duration: 74.60 seconds.



\## Live Cluster Experiments



\### Experiment 1: Healthy Cluster



All five replicas contained 30 characters and 30 operations.

Text and rich-text runs were identical.

Verification duration: 2.69 seconds.

Result: PASS.



\### Experiment 2: Replica Failure



Node5 was deliberately stopped.

The verification tool correctly detected the unavailable replica.

The gateway and four remaining replicas remained healthy.

Verification exit code: 1.

Failure detection result: PASS.



\### Experiment 3: Write During Failure



A new character was appended through the gateway while

node5 was unavailable.



The gateway successfully accepted the operation.

The document increased from 30 to 31 characters.



\### Experiment 4: Replica Recovery



Node5 was restarted.

All five replicas subsequently contained 31 characters

and 31 operations.



Text and rich-text runs matched across all replicas.

Post-restart verification duration: 2.74 seconds.

Result: PASS.



\## Limitations



Verification duration is not an isolated replication

recovery latency measurement.



This experiment checks document and formatting equality

but does not establish seven-day offline durability.



The verification tool does not change the underlying

replication algorithm or improve its performance SLOs.



\## AI Assistance



AI assistance was used to generate implementation,

testing and documentation guidance. Actual contributor

roles are recorded in the project AI-use declaration.

