import { useQuery } from "@tanstack/react-query";
import { getBackendHealth } from "../api";

/** Polls the local speech server so the sidebar can show whether it is up. */
export function useBackendHealth() {
  return useQuery({
    queryKey: ["backend-health"],
    queryFn: getBackendHealth,
    refetchInterval: (query) => (query.state.data?.state === "ready" ? 10_000 : 2_000),
    staleTime: 0,
    retry: false,
  });
}
