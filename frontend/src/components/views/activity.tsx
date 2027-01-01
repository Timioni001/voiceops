import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, formatTime } from "@/lib/api";
import type { AuditEvent, TranscriptExport } from "@/lib/types";

export function ActivityView() {
  const [activity, setActivity] = useState<AuditEvent[] | null>(null);
  const [transcripts, setTranscripts] = useState<TranscriptExport[] | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);

  const load = () => {
    api
      .activity(100)
      .then((d) => setActivity(d.events))
      .catch((e: unknown) =>
        setError(
          e instanceof ApiError ? e.message : "Could not load activity.",
        ),
      );
    api
      .transcripts(50)
      .then((d) => setTranscripts(d.exports))
      .catch(() => {
        /* transcripts are secondary; activity is the main view */
      });
  };

  useEffect(load, []);

  const retrySync = () => {
    setSyncing(true);
    api
      .retryTranscripts()
      .then(() => load())
      .catch((e: unknown) =>
        setError(
          e instanceof ApiError ? e.message : "Box export retry failed.",
        ),
      )
      .finally(() => setSyncing(false));
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-4xl text-foreground sm:text-5xl">
          Activity
        </h1>
        <p className="mt-2 max-w-2xl text-muted-foreground">
          Every operation, with its trace id and outcome.
        </p>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="rounded-2xl border border-border bg-card p-4">
        {activity === null ? (
          <div className="space-y-2">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
            <Skeleton className="h-4 w-4/6" />
          </div>
        ) : activity.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No activity yet. Ask a question to see it here.
          </p>
        ) : (
          <ol className="space-y-2 font-mono text-[0.8rem] leading-relaxed">
            {activity.map((e) => (
              <li key={e.event_id} className="break-words">
                <span className="text-muted-foreground">
                  {formatTime(e.timestamp)}
                </span>
                {" · "}
                {e.event_type} · {e.operation_status} · {e.trace_id}
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-2xl">Transcript exports</h2>
        <Button
          variant="outline"
          size="sm"
          onClick={retrySync}
          disabled={syncing}
          className="min-h-9"
        >
          <RefreshCw
            className={`size-4 ${syncing ? "animate-spin" : ""}`}
            aria-hidden
          />
          {syncing ? "Retrying…" : "Retry Box export"}
        </Button>
      </div>
      <div className="rounded-2xl border border-border bg-card p-4">
        {transcripts === null ? (
          <Skeleton className="h-4 w-2/3" />
        ) : transcripts.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No transcript exports yet.
          </p>
        ) : (
          <ol className="space-y-2 font-mono text-[0.8rem] leading-relaxed">
            {transcripts.map((x) => (
              <li key={x.export_id} className="break-words">
                <span className="text-muted-foreground">
                  {formatTime(x.created_at)}
                </span>
                {" · "}
                {x.status} · {x.export_id.slice(0, 8)}
                {x.last_error ? ` · ${x.last_error}` : ""}
              </li>
            ))}
          </ol>
        )}
      </div>

      <p className="text-sm text-muted-foreground">
        VoiceOps — every answer cited, every source shown word for word.
      </p>
    </div>
  );
}
