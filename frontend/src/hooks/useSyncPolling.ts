/** Sync button polling logic — extracted from Layout.
 *
 * Starts polling /api/v1/sync-status every 3s after the user clicks Sync,
 * stops when the server confirms syncing=false AND last_updated has
 * advanced. Hard timeout at 120s so polling can't get stuck.
 */
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { useHealth, useRefresh, useSyncStatus } from "@/api/queries";

export function useSyncPolling() {
  const health = useHealth();
  const refresh = useRefresh();

  const [pollingUntil, setPollingUntil] = useState<number | null>(null);
  const isPolling = pollingUntil !== null && Date.now() < pollingUntil;

  const sync = useSyncStatus({
    refetchInterval: isPolling || health.data?.scheduler_running ? 3000 : false,
  });

  const lastUpdatedRef = useRef<string | null>(null);

  // Stop polling once syncing=false AND last_updated changed
  useEffect(() => {
    if (!isPolling) return;
    if (sync.data && sync.data.syncing === false) {
      const now = sync.data.last_updated;
      if (lastUpdatedRef.current === null) {
        lastUpdatedRef.current = now ?? "";
        return;
      }
      if (now !== lastUpdatedRef.current) {
        setPollingUntil(null);
        lastUpdatedRef.current = null;
        toast.success("Sync finished");
      }
    }
  }, [sync.data, isPolling]);

  // Hard timeout
  useEffect(() => {
    if (pollingUntil === null) return;
    const remaining = pollingUntil - Date.now();
    if (remaining <= 0) return;
    const t = setTimeout(() => setPollingUntil(null), remaining);
    return () => clearTimeout(t);
  }, [pollingUntil]);

  function triggerSync() {
    lastUpdatedRef.current = sync.data?.last_updated ?? null;
    setPollingUntil(Date.now() + 120_000);
    refresh.mutate(undefined, {
      onSuccess: () => toast.success("Refresh triggered"),
      onError: () => {
        setPollingUntil(null);
        toast.error("Refresh failed");
      },
    });
  }

  return {
    lastUpdated: health.data?.last_updated ?? null,
    isSyncing: sync.data?.syncing || isPolling,
    isPending: refresh.isPending,
    triggerSync,
  };
}
