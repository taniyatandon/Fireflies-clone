"use client";

import { CheckCircle2, Database, RefreshCw, ServerCrash } from "lucide-react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useHealthQuery } from "@/hooks/use-health";

export function HealthStatus() {
  const { data, isLoading, isError, error, refetch, isFetching } =
    useHealthQuery();

  const handleRefresh = async () => {
    const result = await refetch();
    if (result.isSuccess) {
      toast.success("Backend API and SQLite database are connected.");
    } else if (result.error) {
      toast.error(result.error.message);
    }
  };

  return (
    <Card className="w-full border-border bg-card shadow-xs">
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div className="space-y-1">
          <CardTitle className="text-base font-semibold text-foreground">
            Workspace Connectivity
          </CardTitle>
          <CardDescription className="text-sm text-muted-foreground">
            Proxied via{" "}
            <code className="rounded bg-muted px-1.5 py-0.5 text-xs text-foreground">
              /api/health
            </code>{" "}
            to FastAPI
          </CardDescription>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={handleRefresh}
          disabled={isFetching}
          className="border-border"
        >
          <RefreshCw
            className={`mr-1.5 h-3.5 w-3.5 ${isFetching ? "animate-spin" : ""}`}
          />
          Check
        </Button>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {isLoading ? (
          <div className="flex items-center gap-2 text-muted-foreground">
            <RefreshCw className="h-4 w-4 animate-spin text-accent-foreground" />
            <span>Checking FastAPI and SQLite status...</span>
          </div>
        ) : isError ? (
          <div className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 p-3 text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            <ServerCrash className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-medium">Backend unreachable</p>
              <p className="text-xs opacity-90">
                {error instanceof Error
                  ? error.message
                  : "Start FastAPI on port 8000."}
              </p>
            </div>
          </div>
        ) : data ? (
          <div className="grid gap-2.5 sm:grid-cols-2">
            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/60 px-3 py-2.5">
              <div className="flex items-center gap-2 text-foreground">
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                <span className="font-medium">API</span>
              </div>
              <Badge className="bg-accent text-accent-foreground hover:bg-accent">
                {data.status} ({data.environment})
              </Badge>
            </div>
            <div className="flex items-center justify-between rounded-lg border border-border bg-muted/60 px-3 py-2.5">
              <div className="flex items-center gap-2 text-foreground">
                <Database className="h-4 w-4 text-accent-foreground" />
                <span className="font-medium">SQLite</span>
              </div>
              <Badge
                variant="secondary"
                className="bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
              >
                {data.database}
              </Badge>
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
