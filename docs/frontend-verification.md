# SyncWrite Frontend Verification

Assigned member: Ali Hamza (230666)

Implementation and experiments performed by:
Muhammad Rehan (230638), with AI assistance.

## Implemented Features

- React and TypeScript document editor.
- Custom browser sequence CRDT.
- Rich-text bold and italic formatting.
- Per-user undo.
- IndexedDB persistent document storage.
- Persistent replica identity.
- Service worker for offline application loading.
- Automatic distributed backend synchronization.
- Gateway and replica failure recovery.
- Live distributed system monitoring dashboard.
- Dockerized Nginx frontend.

## Verified Results

- Complete Python regression suite: 31 tests passed.
- Synchronization protocol tests: 6 tests passed.
- Five backend replicas across two simulated regions.
- Independent browser clients synchronized successfully.
- Offline editing continued during server outages.
- Gateway failure and automatic recovery demonstrated.
- Replica failure and recovery demonstrated.
- Final replica recovery: 121 characters and 645 operations
  on each of the five replicas.
- Unique text states: 1.
- Unique rich-text states: 1.
- Nine-container Docker deployment verified.

See final-frontend-tests.txt and final-python-tests.txt
for automated regression test results.

## Limitations

- Editor synchronization exchanges full operation histories.
- Garbage collection is disabled in editor mode.
- Backend document state is stored in memory.
- Seven-day offline retention is not fully verified.
- Earlier fault campaign results did not satisfy the
  required high-concurrency latency and availability SLOs.
- Document titles are local metadata.

## AI Assistance

AI assistance was used for code development,
troubleshooting, testing guidance and documentation.
Experiments were performed on the project development PC.
