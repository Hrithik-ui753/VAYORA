import { useCallback, useEffect, useState } from "react";
import { fetchHistoricalConditions } from "../api";
import { ApiClientError } from "../api/client";
import type { HistoricalConditionsResponse, Meta } from "../types";

export interface HistoricalErrorInfo {
  status: number | null;
  code: string | null;
  title: string;
  message: string;
}

export function historicalErrorInfo(error: unknown): HistoricalErrorInfo {
  if (error instanceof ApiClientError) {
    if (error.status === 401) {
      return {
        status: 401,
        code: error.code,
        title: "Sign in required",
        message: "Authentication is required to view historical conditions. Sign in again and retry.",
      };
    }
    if (error.status === 403) {
      return {
        status: 403,
        code: error.code,
        title: "Access unavailable",
        message: "You do not have access to historical conditions for this ground.",
      };
    }
    if (error.status === 404) {
      return {
        status: 404,
        code: error.code,
        title: "Historical conditions unavailable",
        message: "Historical conditions were not found for this ground.",
      };
    }
    if (error.status === 429) {
      return {
        status: 429,
        code: error.code,
        title: "Too many requests",
        message: "The service is busy. Wait a moment and retry.",
      };
    }
    if (error.status >= 500) {
      return {
        status: error.status,
        code: error.code,
        title: "Historical conditions service error",
        message: "The historical conditions service is temporarily unavailable. Retry shortly.",
      };
    }
    return {
      status: error.status,
      code: error.code,
      title: "Historical conditions unavailable",
      message: error.message || "Unable to load historical conditions.",
    };
  }
  return {
    status: null,
    code: null,
    title: "Historical conditions unavailable",
    message: error instanceof Error ? error.message : "Unable to load historical conditions.",
  };
}

export interface UseHistoricalConditionsResult {
  data: HistoricalConditionsResponse | null;
  loading: boolean;
  error: HistoricalErrorInfo | null;
  meta: Meta | null;
  reload: () => void;
}

interface HistoricalRequestState {
  key: string;
  status: "idle" | "loading" | "success" | "error";
  data: HistoricalConditionsResponse | null;
  error: Error | null;
  meta: Meta | null;
}

export function useHistoricalConditions(
  groundId: string,
  practiceHorizonHours = 24
): UseHistoricalConditionsResult {
  const [tick, setTick] = useState(0);
  const requestKey = `${groundId}:${practiceHorizonHours}:${tick}`;
  const [state, setState] = useState<HistoricalRequestState>({
    key: "",
    status: "idle",
    data: null,
    error: null,
    meta: null,
  });

  const reload = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    if (!groundId) return;
    let active = true;

    fetchHistoricalConditions(groundId, practiceHorizonHours)
      .then((response) => {
        if (!active) return;
        setState({
          key: requestKey,
          status: "success",
          data: response.data,
          error: null,
          meta: response.meta,
        });
      })
      .catch((err: unknown) => {
        if (!active) return;
        setState({
          key: requestKey,
          status: "error",
          data: null,
          error: err instanceof Error ? err : new Error(String(err)),
          meta: null,
        });
      });

    return () => {
      active = false;
    };
  }, [groundId, practiceHorizonHours, requestKey]);

  const current = state.key === requestKey;
  const loading = groundId ? !current || state.status === "loading" : false;
  const error =
    groundId && current && state.status === "error" && state.error
      ? historicalErrorInfo(state.error)
      : null;

  return {
    data: groundId && current && state.status === "success" ? state.data : null,
    loading,
    error,
    meta: groundId && current ? state.meta : null,
    reload,
  };
}
