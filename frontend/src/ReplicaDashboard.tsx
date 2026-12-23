import { useEffect, useState } from "react";

interface ReplicaInfo {
  node: string;
  region: string | null;
  available: boolean;
  chars: number | null;
  operations: number | null;
  latencyMs: number | null;
  error?: string;
}

interface ClusterInfo {
  ok: boolean;
  gateway: string;
  total: number;
  available: number;
  uniqueTextStates: number;
  uniqueRichStates: number;
  converged: boolean;
  checkedAt: string;
  nodes: ReplicaInfo[];
}

interface DashboardProps {
  enabled: boolean;
}

export default function ReplicaDashboard(
  props: DashboardProps
) {
  return (
    <ReplicaDashboardSession
      key={String(props.enabled)}
      {...props}
    />
  );
}

function ReplicaDashboardSession({
  enabled,
}: DashboardProps) {

  const [cluster, setCluster] =
    useState<ClusterInfo | null>(null);

  const [error, setError] = useState("");

  useEffect(() => {

    if (!enabled) return;

    let stopped = false;
    let timer = 0;

    const controller = new AbortController();

    async function refreshCluster() {

      const requestController = new AbortController();

      const cancelRequest = () => {
        requestController.abort();
      };

      if (controller.signal.aborted) {
        requestController.abort();
      } else {
        controller.signal.addEventListener(
          "abort",
          cancelRequest,
          { once: true }
        );
      }

      const timeout = window.setTimeout(
        cancelRequest,
        8000
      );

      try {
        const response = await fetch(
          "/api/cluster",
          {
            cache: "no-store",

            signal: requestController.signal,
          }
        );

        if (!response.ok) {
          throw new Error(
            `Gateway returned ${response.status}`
          );
        }

        const result =
          (await response.json()) as ClusterInfo;

        if (
          !result.ok ||
          !Array.isArray(result.nodes)
        ) {
          throw new Error(
            "Invalid cluster response"
          );
        }

        if (!stopped) {
          setCluster(result);
          setError("");
        }

      } catch (error) {

        if (!stopped) {
          setCluster(null);

          setError(String(error));
        }

      } finally {

        window.clearTimeout(timeout);

        controller.signal.removeEventListener(
          "abort",
          cancelRequest
        );

        if (!stopped) {
          timer = window.setTimeout(
            () => void refreshCluster(),
            5000
          );
        }
      }
    }

    timer = window.setTimeout(
      () => void refreshCluster(),
      0
    );

    return () => {
      stopped = true;

      window.clearTimeout(timer);

      controller.abort();
    };

  }, [enabled]);

  return (
    <section className="cluster-dashboard">

      {/* DASHBOARD HEADER */}

      <div className="cluster-heading">

        <div>

          <h2>Distributed System Monitor</h2>

          <p>
            Live gateway and replica status
          </p>

        </div>

        <span
          className={
            enabled && cluster
              ? "monitor-badge monitor-live"
              : "monitor-badge monitor-offline"
          }
        >
          {enabled && cluster
            ? "● Live monitoring"
            : !enabled
              ? "Monitoring paused"
              : "Gateway unavailable"}
        </span>

      </div>

      {!enabled && (
        <div className="monitor-message">
          Enable online mode to monitor
          the distributed replicas.
        </div>
      )}

      {enabled && !cluster && (
        <div className="monitor-message">

          {error
            ? "Gateway unavailable. Replica health is unknown."
            : "Collecting cluster information..."}

        </div>
      )}

      {enabled && cluster && (
        <>

          {/* CLUSTER SUMMARY */}

          <div className="cluster-summary">

            <div className="summary-card">

              <span>Available replicas</span>

              <strong>
                {cluster.available}/{cluster.total}
              </strong>

            </div>

            <div className="summary-card">

              <span>Unique text states</span>

              <strong>
                {cluster.uniqueTextStates}
              </strong>

            </div>

            <div className="summary-card">

              <span>Unique rich-text states</span>

              <strong>
                {cluster.uniqueRichStates}
              </strong>

            </div>

            <div className="summary-card">

              <span>Cluster convergence</span>

              <strong
                className={
                  cluster.converged
                    ? "convergence-success"
                    : "convergence-warning"
                }
              >
                {cluster.converged
                  ? "Converged"
                  : "Not confirmed"}
              </strong>

            </div>

          </div>

          {/* INDIVIDUAL REPLICA CARDS */}

          <div className="replica-grid">

            {cluster.nodes.map((node) => (

              <article
                className={
                  node.available
                    ? "replica-monitor-card"
                    : "replica-monitor-card replica-down"
                }
                key={node.node}
              >

                <div className="replica-monitor-header">

                  <div className="server-icon">
                    ◆
                  </div>

                  <span
                    className={
                      node.available
                        ? "node-online"
                        : "node-offline"
                    }
                  >
                    {node.available
                      ? "Online"
                      : "Unavailable"}
                  </span>

                </div>

                <h3>
                  {node.node.toUpperCase()}
                </h3>

                <div className="replica-region">

                  {node.region || "Region unknown"}

                </div>

                <div className="replica-metric">

                  <span>Characters</span>

                  <strong>
                    {node.chars ?? "-"}
                  </strong>

                </div>

                <div className="replica-metric">

                  <span>Operations</span>

                  <strong>
                    {node.operations ?? "-"}
                  </strong>

                </div>

                <div className="replica-metric">

                  <span>Response time</span>

                  <strong>
                    {node.latencyMs !== null
                      ? `${node.latencyMs} ms`
                      : "-"}
                  </strong>

                </div>

              </article>

            ))}

          </div>

          {/* CLUSTER CONVERGENCE MESSAGE */}

          <div
            className={
              cluster.converged
                ? "convergence-message convergence-ok"
                : "convergence-message convergence-pending"
            }
          >

            {cluster.converged
              ? "All replicas returned identical document text and rich-text formatting."
              : "Full-cluster convergence is not confirmed. One or more replicas may be unavailable or synchronizing."}

          </div>

          <div className="monitor-footer">

            <span>
              Gateway: {cluster.gateway}
            </span>

            <span>
              Last checked:{" "}
              {new Date(
                cluster.checkedAt
              ).toLocaleTimeString()}
            </span>

          </div>

        </>
      )}

    </section>
  );
}