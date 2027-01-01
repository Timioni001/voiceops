import { GitBranch, RefreshCw, Trash2 } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatTime } from "@/lib/api";
import type { OpsEvent, StatusResponse, SystemCheck } from "@/lib/types";

function SystemStatusDot({
  ok,
  statusCode,
}: {
  ok: boolean;
  statusCode: number | null;
}) {
  const cls = ok
    ? "bg-success"
    : statusCode !== null
      ? "bg-destructive"
      : "bg-muted-foreground";
  return (
    <span className={`size-2.5 shrink-0 rounded-full ${cls}`} aria-hidden />
  );
}

export function SystemsCard({
  systems,
  checkedAt,
}: {
  systems: SystemCheck[];
  checkedAt: string;
}) {
  return (
    <div className="space-y-1">
      {systems.map((s) => (
        <div
          key={s.url}
          className="flex items-start gap-3 border-b border-border py-3 last:border-0"
        >
          <SystemStatusDot ok={s.ok} statusCode={s.status_code} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="font-semibold leading-snug">{s.name}</p>
              {s.is_sample && <Badge variant="secondary">Sample</Badge>}
            </div>
            <p className="truncate font-mono text-xs text-muted-foreground">
              {s.url}
            </p>
          </div>
          <p className="shrink-0 text-right text-sm">
            <strong>
              {s.ok ? "Up" : s.status_code !== null ? "Down" : "Unreachable"}
            </strong>
            {s.status_code !== null && (
              <span className="text-muted-foreground">
                {" "}
                · HTTP {s.status_code} · {s.latency_ms} ms
              </span>
            )}
          </p>
        </div>
      ))}
      <p className="pt-2 text-xs text-muted-foreground">
        Last checked: {formatTime(checkedAt)}
      </p>
    </div>
  );
}

interface SystemsViewProps {
  status: StatusResponse | null;
  systems: SystemCheck[] | null;
  systemsCheckedAt: string | null;
  systemsError: string | null;
  checking: boolean;
  onRefreshSystems: () => void;
  events: OpsEvent[] | null;
  eventsError: string | null;
  onDeleteEvent: (eventId: string) => void;
  sampleLoaded: boolean;
  onLoadSamples: () => void;
  onRemoveSamples: () => void;
  githubConnected: boolean;
  onSyncGitHub: () => void;
  onOpenFlyDashboard: () => void;
}

export function SystemsView(props: SystemsViewProps) {
  const { status, systems, systemsError, checking, onRefreshSystems } = props;
  const empty =
    systems !== null &&
    systems.length === 0 &&
    (status?.indexed_events ?? 0) === 0;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-4xl text-foreground sm:text-5xl">
          Your systems
        </h1>
        <p className="mt-2 max-w-2xl text-muted-foreground">
          Every status below comes from a fresh check run when you open this
          page. VoiceOps never reports a site as up from a cached result.
        </p>
      </div>

      {empty && (
        <Alert>
          <AlertTitle>Connect GitHub to see your systems</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>
              Nothing is connected yet. Connect GitHub and VoiceOps will watch
              your repositories and answer questions about them — or load the
              sample data to try it first.
            </p>
            <span className="flex flex-wrap gap-2">
              <Button
                size="sm"
                onClick={props.onOpenFlyDashboard}
                className="min-h-11 bg-primary text-primary-foreground hover:bg-primary/90"
              >
                <GitBranch className="size-4" aria-hidden /> Connect GitHub
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={props.onLoadSamples}
                className="min-h-11"
              >
                Try the sample data
              </Button>
            </span>
          </AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader className="flex flex-row items-start justify-between gap-3 space-y-0">
          <div>
            <CardTitle>Systems</CardTitle>
            <CardDescription>Checked live, on demand.</CardDescription>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={onRefreshSystems}
            disabled={checking}
            className="min-h-9 shrink-0"
          >
            <RefreshCw
              className={`size-4 ${checking ? "animate-spin" : ""}`}
              aria-hidden
            />
            {checking ? "Checking…" : "Refresh"}
          </Button>
        </CardHeader>
        <CardContent>
          {checking && systems === null ? (
            <div className="space-y-3">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : systemsError ? (
            <Alert variant="destructive">
              <AlertTitle>Health check failed</AlertTitle>
              <AlertDescription>
                {systemsError} Press Refresh to try again.
              </AlertDescription>
            </Alert>
          ) : systems && systems.length > 0 ? (
            <SystemsCard
              systems={systems}
              checkedAt={props.systemsCheckedAt ?? new Date().toISOString()}
            />
          ) : (
            <p className="text-sm text-muted-foreground">
              No systems are monitored yet. Connect GitHub, or load the sample
              data to see a sample system here.
            </p>
          )}
        </CardContent>
      </Card>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          {
            label: "Events indexed",
            value: status ? String(status.indexed_events) : "—",
          },
          { label: "Retrieval", value: status ? status.retrieval : "—" },
          {
            label: "Latest event",
            value: status?.latest_event_time
              ? formatTime(status.latest_event_time)
              : "None yet",
          },
          { label: "Read-only", value: "Yes" },
        ].map((s) => (
          <Card key={s.label}>
            <CardContent className="p-4">
              <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                {s.label}
              </p>
              <p className="mt-1 text-lg leading-snug font-semibold break-words">
                {s.value}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {props.githubConnected && (
          <Button
            onClick={props.onSyncGitHub}
            className="min-h-11 bg-primary text-primary-foreground hover:bg-primary/90"
          >
            <GitBranch className="size-4" aria-hidden /> Sync commits from
            GitHub
          </Button>
        )}
        {props.sampleLoaded ? (
          <Button
            variant="outline"
            onClick={props.onRemoveSamples}
            className="min-h-11"
          >
            <Trash2 className="size-4" aria-hidden /> Remove sample data
          </Button>
        ) : (
          <Button
            variant="outline"
            onClick={props.onLoadSamples}
            className="min-h-11"
          >
            Load sample data
          </Button>
        )}
      </div>

      <div>
        <h2 className="font-display text-2xl">Recent events</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          The latest synced ops events. Each one can be cited in an answer.
        </p>
        <div className="mt-4 space-y-2">
          {props.events === null ? (
            <>
              <Skeleton className="h-16 w-full" />
              <Skeleton className="h-16 w-full" />
            </>
          ) : props.eventsError ? (
            <Alert variant="destructive">
              <AlertDescription>
                Could not load events: {props.eventsError}
              </AlertDescription>
            </Alert>
          ) : props.events.length === 0 ? (
            <Card>
              <CardContent className="p-5 text-sm text-muted-foreground">
                No ops events have been synced yet. Connect GitHub to sync your
                systems, or load the sample data to try VoiceOps.
              </CardContent>
            </Card>
          ) : (
            props.events.map((e) => (
              <Card key={e.event_id}>
                <CardContent className="flex items-start gap-3 p-4">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="font-semibold leading-snug">{e.title}</p>
                      {Boolean(e.is_sample) && (
                        <Badge variant="secondary">Sample</Badge>
                      )}
                    </div>
                    <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">
                      {e.event_text}
                    </p>
                    <p className="mt-1 font-mono text-xs text-muted-foreground">
                      {e.source} · {e.kind} · {formatTime(e.event_time)}
                    </p>
                  </div>
                  <span className="flex shrink-0 items-center gap-1">
                    {e.url && (
                      <Button
                        variant="ghost"
                        size="sm"
                        asChild
                        className="min-h-9"
                      >
                        <a
                          href={e.url}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          Open
                        </a>
                      </Button>
                    )}
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => props.onDeleteEvent(e.event_id)}
                      aria-label={`Delete event ${e.title}`}
                      className="size-9 text-muted-foreground hover:text-destructive"
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  </span>
                </CardContent>
              </Card>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
