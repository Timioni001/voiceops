import { GitBranch } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { HalftoneGlobe } from "@/components/brand";
import { SeasonalSnow } from "@/components/seasonal";
import { SEASONAL_SPICE_ENABLED } from "@/lib/seasonal";
import { Composer } from "@/components/composer";
import { Messages } from "@/components/messages";
import { SystemsCard } from "@/components/views/systems";
import type { StatusResponse, SystemCheck, ThreadMessage } from "@/lib/types";

interface AskViewProps {
  messages: ThreadMessage[];
  sending: boolean;
  speak: boolean;
  onSpeakChange: (speak: boolean) => void;
  onAsk: (question: string, inputType: "text" | "voice") => void;
  onOpenCitation: (citationId: string) => void;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
  status: StatusResponse | null;
  systems: SystemCheck[] | null;
  systemsCheckedAt: string | null;
  systemsError: string | null;
  checkingSystems: boolean;
  onRefreshSystems: () => void;
  sampleLoaded: boolean;
  onLoadSamples: () => void;
  onOpenFlyDashboard: () => void;
}

function Hero({ onAskFirst }: { onAskFirst: () => void }) {
  return (
    <section
      aria-label="VoiceOps introduction"
      className="relative overflow-hidden rounded-3xl border border-border bg-[#0a0a0a] px-6 py-12 text-center sm:px-10 sm:py-16"
    >
      <div
        className="absolute bottom-0 left-1/2 h-56 w-[36rem] -translate-x-1/2 rounded-full bg-[#e8b93c]/20 blur-3xl"
        aria-hidden
      />
      <HalftoneGlobe className="absolute inset-x-0 bottom-0 h-48 w-full opacity-90" />
      {/* Seasonal spice — gold snow over the globe. Remove with the flag
          in frontend/src/lib/seasonal.ts after 2027-01-02. */}
      <SeasonalSnow />
      <div className="relative">
        <h1 className="font-display mx-auto mt-6 max-w-3xl text-[clamp(2.5rem,7vw,4.5rem)] text-white">
          Talk to your
          <br />
          <span className="text-[#6b7280]">infrastructure.</span>
        </h1>
        <p className="mx-auto mt-5 max-w-md text-[0.9375rem] leading-relaxed text-muted-foreground">
          VoiceOps answers questions about your systems with the exact log line,
          commit or status check behind every claim.
        </p>
        <div className="mt-8">
          <Button
            size="lg"
            onClick={onAskFirst}
            className="min-h-12 rounded-full px-7 text-base font-semibold"
          >
            Ask a question
          </Button>
        </div>
        <div className="mt-8 flex flex-wrap items-center justify-center gap-2">
          {[
            { dot: "bg-gold-bright", label: "Every claim cited" },
            { dot: "bg-success", label: "Live status checks" },
            { dot: "bg-violet-dot", label: "No source, no answer" },
          ].map((c) => (
            <span
              key={c.label}
              className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-[0.6875rem] font-medium tracking-wide text-white/85 uppercase"
            >
              <span className={`size-1.5 rounded-full ${c.dot}`} aria-hidden />
              {c.label}
            </span>
          ))}
        </div>
        <p className="mt-6 text-xs text-white/40">
          Read-only. VoiceOps observes; it does not change your systems.
        </p>
      </div>
    </section>
  );
}

export function AskView(props: AskViewProps) {
  const { messages, status } = props;
  const isEmpty = messages.length === 0;
  const loaded = status !== null && props.systems !== null;
  const nothingConnected =
    loaded &&
    (status?.indexed_events ?? 0) === 0 &&
    (props.systems?.length ?? 0) === 0;

  return (
    <div className="space-y-6 pb-6">
      {isEmpty && <Hero onAskFirst={() => props.inputRef.current?.focus()} />}

      {isEmpty && nothingConnected && (
        <Alert>
          <AlertTitle>Connect GitHub to see your systems</AlertTitle>
          <AlertDescription className="space-y-3">
            {/* Seasonal spice — one-line festive greeting. Remove with the
                flag in frontend/src/lib/seasonal.ts after 2027-01-02. */}
            {SEASONAL_SPICE_ENABLED && (
              <p className="font-medium text-[#e8b93c]">
                Happy Hack-mas — ask what changed while you were away.
              </p>
            )}
            <p>
              This workspace is empty. Connect GitHub and VoiceOps will watch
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

      {isEmpty && (
        <section aria-label="Systems right now" className="space-y-3">
          <h2 className="font-display text-3xl sm:text-4xl">
            Your systems, right now.
          </h2>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Live health of the services VoiceOps watches. Every status comes
            from a fresh check, never from a cache.
          </p>
          <Card>
            <CardContent className="p-5">
              {props.checkingSystems && props.systems === null ? (
                <div className="space-y-3">
                  <Skeleton className="h-10 w-full" />
                  <Skeleton className="h-10 w-full" />
                </div>
              ) : props.systemsError ? (
                <Alert variant="destructive">
                  <AlertDescription>
                    Health check failed: {props.systemsError}{" "}
                    <Button
                      variant="link"
                      size="sm"
                      onClick={props.onRefreshSystems}
                      className="h-auto p-0 text-inherit underline"
                    >
                      Try again
                    </Button>
                  </AlertDescription>
                </Alert>
              ) : props.systems && props.systems.length > 0 ? (
                <SystemsCard
                  systems={props.systems}
                  checkedAt={props.systemsCheckedAt ?? new Date().toISOString()}
                />
              ) : (
                <p className="text-sm text-muted-foreground">
                  No systems are monitored yet. Connect GitHub, or load the
                  sample data to see a sample system here.
                </p>
              )}
            </CardContent>
          </Card>
          <p className="text-sm text-muted-foreground">
            Try: “What changed in production today?” or “Is the Sample Site up
            right now?”
          </p>
        </section>
      )}

      {!isEmpty && (
        <div className="mx-auto max-w-3xl">
          <Messages
            messages={messages}
            sending={props.sending}
            onOpenCitation={props.onOpenCitation}
          />
        </div>
      )}

      <div className={isEmpty ? "" : "mx-auto max-w-3xl"}>
        <Composer
          onAsk={props.onAsk}
          speak={props.speak}
          onSpeakChange={props.onSpeakChange}
          sending={props.sending}
          inputRef={props.inputRef}
        />
      </div>
    </div>
  );
}
