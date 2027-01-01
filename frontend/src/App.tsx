import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { toast } from "sonner";
import { ThemeProvider } from "next-themes";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";
import { Skeleton } from "@/components/ui/skeleton";
import { AskView } from "@/components/ask-view";
import { showApiError } from "@/lib/errors";
import { BottomNav, TopBar, type View } from "@/components/layout";
import { api, ApiError } from "@/lib/api";
import type {
  ConversationMessage,
  OpsEvent,
  StatusResponse,
  SystemCheck,
  ThreadMessage,
} from "@/lib/types";

const SystemsView = lazy(() =>
  import("@/components/views/systems").then((m) => ({
    default: m.SystemsView,
  })),
);
const HistoryView = lazy(() =>
  import("@/components/views/history").then((m) => ({
    default: m.HistoryView,
  })),
);
const ActivityView = lazy(() =>
  import("@/components/views/activity").then((m) => ({
    default: m.ActivityView,
  })),
);
// Command palette and dialogs load on demand: cmdk + Radix dialog stay out of
// the first-load chunk (they only run when the user opens them).
const CommandPalette = lazy(() =>
  import("@/components/command-palette").then((m) => ({
    default: m.CommandPalette,
  })),
);
const WhyDialog = lazy(() =>
  import("@/components/dialogs").then((m) => ({ default: m.WhyDialog })),
);
const LoginDialog = lazy(() =>
  import("@/components/dialogs").then((m) => ({ default: m.LoginDialog })),
);

const VIEWS: View[] = ["ask", "systems", "history", "activity"];

function viewFromHash(): View {
  const hash = window.location.hash.replace(/^#/, "").split("?")[0];
  return (VIEWS as string[]).includes(hash) ? (hash as View) : "ask";
}

let threadSeq = 0;
function nextId(): string {
  threadSeq += 1;
  return `m-${Date.now()}-${threadSeq}`;
}

export default function App() {
  const [view, setView] = useState<View>(() => viewFromHash());
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [systems, setSystems] = useState<SystemCheck[] | null>(null);
  const [systemsCheckedAt, setSystemsCheckedAt] = useState<string | null>(null);
  const [systemsError, setSystemsError] = useState<string | null>(null);
  const [checkingSystems, setCheckingSystems] = useState(false);
  const [events, setEvents] = useState<OpsEvent[] | null>(null);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [speak, setSpeak] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [whyCitationId, setWhyCitationId] = useState<string | null>(null);
  const [loginOpen, setLoginOpen] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const sampleLoaded = (status?.sample_events ?? 0) > 0;

  const navigate = useCallback((v: View) => {
    window.location.hash = v;
    setView(v);
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const onHash = () => setView(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const refreshStatus = useCallback(() => {
    api
      .status()
      .then((s) => {
        setStatus(s);
        if (s.auth_enabled) setLoginOpen(true);
      })
      .catch(() => {
        /* status is best-effort on boot; views show their own errors */
      });
  }, []);

  const refreshSystems = useCallback(() => {
    setCheckingSystems(true);
    setSystemsError(null);
    api
      .systems()
      .then((d) => {
        setSystems(d.systems);
        setSystemsCheckedAt(d.checked_at);
      })
      .catch((e: unknown) => {
        setSystemsError(
          e instanceof ApiError ? e.message : "Health check failed.",
        );
      })
      .finally(() => setCheckingSystems(false));
  }, []);

  const refreshEvents = useCallback(() => {
    api
      .events(20)
      .then((d) => {
        setEvents(d.events);
        setEventsError(null);
      })
      .catch((e: unknown) => {
        setEventsError(
          e instanceof ApiError ? e.message : "Could not load events.",
        );
      });
  }, []);

  const sendQuestion = useCallback(
    (question: string, inputType: "text" | "voice") => {
      const q = question.trim();
      if (!q || sending) return;
      setSending(true);
      setMessages((ms) => [
        ...ms,
        {
          id: nextId(),
          role: "user",
          content: q,
          citations: [],
          evidence: "missing",
          grounded: false,
        },
      ]);
      setView("ask");
      window.location.hash = "ask";
      api
        .chat(q, { conversationId, inputType, speak })
        .then((data) => {
          setConversationId(data.conversation_id);
          setMessages((ms) => [
            ...ms,
            {
              id: nextId(),
              role: "assistant",
              content: data.answer,
              citations: data.citations,
              evidence: data.evidence,
              grounded: data.grounded,
              audioBase64: data.audio_base64,
              audioMime: data.audio_mime,
            },
          ]);
          if (data.audio_error) {
            toast.error(`Voice answer failed: ${data.audio_error}`);
          }
          refreshStatus();
        })
        .catch((e: unknown) => {
          if (e instanceof ApiError && e.status === 401) {
            setLoginOpen(true);
            toast.error("Log in to continue.");
          } else {
            setMessages((ms) => [
              ...ms,
              {
                id: nextId(),
                role: "assistant",
                content:
                  e instanceof ApiError
                    ? e.message
                    : "Something went wrong. Try again.",
                citations: [],
                evidence: "missing",
                grounded: false,
                isError: true,
              },
            ]);
          }
        })
        .finally(() => setSending(false));
    },
    [conversationId, sending, speak, refreshStatus],
  );

  // Boot: status + systems for the Ask hero preview.
  useEffect(() => {
    refreshStatus();
    refreshSystems();
    // Deep link: ?ask=... asks the question on load (demo links, bookmarks).
    try {
      const preset = new URLSearchParams(window.location.search).get("ask");
      if (preset && preset.trim()) {
        window.setTimeout(() => sendQuestion(preset.trim(), "text"), 300);
      }
    } catch {
      /* ignore */
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (view === "systems") {
      refreshSystems();
      refreshEvents();
      refreshStatus();
    }
  }, [view, refreshSystems, refreshEvents, refreshStatus]);

  // GitHub is connected in the Fly.io dashboard, not in VoiceOps: the
  // empty-state "Connect GitHub" buttons open the dashboard (the old
  // Integrations view, which showed the connected Box account, is gone).
  const openFlyDashboard = useCallback(() => {
    window.open("https://fly.io/dashboard", "_blank", "noopener,noreferrer");
  }, []);

  const newConversation = useCallback(() => {
    setConversationId(null);
    setMessages([]);
    navigate("ask");
    inputRef.current?.focus();
  }, [navigate]);

  const openConversation = useCallback(
    (id: string) => {
      api
        .conversation(id)
        .then((conv) => {
          setConversationId(conv.conversation_id);
          const msgs: ThreadMessage[] = (conv.messages ?? []).map(
            (m: ConversationMessage) => ({
              id: m.message_id,
              role: m.role,
              content: m.content,
              citations: m.role === "assistant" ? m.citations : [],
              evidence: m.role === "assistant" ? "cited" : "missing",
              grounded: m.role === "assistant",
            }),
          );
          setMessages(msgs);
          navigate("ask");
        })
        .catch((e: unknown) =>
          showApiError(e, "Could not open that conversation."),
        );
    },
    [navigate],
  );

  const loadSamples = useCallback(() => {
    api
      .loadSamples()
      .then((r) => {
        toast.success(
          `Sample data loaded: ${r.stored ?? 0} events. They are labelled Sample.`,
        );
        refreshStatus();
        refreshSystems();
        refreshEvents();
      })
      .catch((e: unknown) => showApiError(e, "Could not load sample data."));
  }, [refreshStatus, refreshSystems, refreshEvents]);

  const removeSamples = useCallback(() => {
    api
      .removeSamples()
      .then((r) => {
        toast.success(
          `Sample data removed: ${r.events_removed ?? 0} events. The workspace is empty again.`,
        );
        refreshStatus();
        refreshSystems();
        refreshEvents();
      })
      .catch((e: unknown) => showApiError(e, "Could not remove sample data."));
  }, [refreshStatus, refreshSystems, refreshEvents]);

  const syncGitHub = useCallback(() => {
    toast.info("Syncing commits from GitHub…");
    api
      .syncGitHub()
      .then((r) => {
        toast.success(
          `Synced ${r.commits_found} commits from ${r.repos_synced} repositories.`,
        );
        refreshStatus();
        refreshSystems();
        refreshEvents();
      })
      .catch((e: unknown) => showApiError(e, "GitHub sync failed."));
  }, [refreshStatus, refreshSystems, refreshEvents]);

  const deleteEvent = useCallback(
    (eventId: string) => {
      api
        .deleteEvent(eventId)
        .then(() => {
          toast.success("Event deleted. It can no longer be cited.");
          refreshStatus();
          refreshEvents();
        })
        .catch((e: unknown) => showApiError(e, "Could not delete that event."));
    },
    [refreshStatus, refreshEvents],
  );

  const logout = useCallback(() => {
    api
      .logout()
      .then(() => window.location.reload())
      .catch(() => window.location.reload());
  }, []);

  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false}>
      <TooltipProvider>
        <div className="flex min-h-svh flex-col bg-background text-foreground">
          <TopBar
            view={view}
            onNavigate={navigate}
            onNewConversation={newConversation}
            onOpenPalette={() => setPaletteOpen(true)}
            authEnabled={status?.auth_enabled ?? false}
            onLogin={() => setLoginOpen(true)}
            onLogout={logout}
          />
          <main className="mx-auto w-full max-w-6xl flex-1 px-4 pt-6 pb-24 sm:px-6 md:pb-10">
            {view === "ask" && (
              <AskView
                messages={messages}
                sending={sending}
                speak={speak}
                onSpeakChange={setSpeak}
                onAsk={sendQuestion}
                onOpenCitation={setWhyCitationId}
                inputRef={inputRef}
                status={status}
                systems={systems}
                systemsCheckedAt={systemsCheckedAt}
                systemsError={systemsError}
                checkingSystems={checkingSystems}
                onRefreshSystems={refreshSystems}
                sampleLoaded={sampleLoaded}
                onLoadSamples={loadSamples}
                onOpenFlyDashboard={openFlyDashboard}
              />
            )}
            <Suspense
              fallback={
                <div className="space-y-3 pt-4" aria-label="Loading view">
                  <Skeleton className="h-10 w-64" />
                  <Skeleton className="h-32 w-full" />
                  <Skeleton className="h-32 w-full" />
                </div>
              }
            >
              {view === "systems" && (
                <SystemsView
                  status={status}
                  systems={systems}
                  systemsCheckedAt={systemsCheckedAt}
                  systemsError={systemsError}
                  checking={checkingSystems}
                  onRefreshSystems={refreshSystems}
                  events={events}
                  eventsError={eventsError}
                  onDeleteEvent={deleteEvent}
                  sampleLoaded={sampleLoaded}
                  onLoadSamples={loadSamples}
                  onRemoveSamples={removeSamples}
                  githubConnected={status?.github_connected ?? false}
                  onSyncGitHub={syncGitHub}
                  onOpenFlyDashboard={openFlyDashboard}
                />
              )}
              {view === "history" && (
                <HistoryView onOpenConversation={openConversation} />
              )}
              {view === "activity" && <ActivityView />}
            </Suspense>
          </main>
          <BottomNav view={view} onNavigate={navigate} />
          <footer className="border-t border-border py-6 pb-24 text-center text-xs text-muted-foreground md:pb-6">
            VoiceOps — every answer cited, every source shown word for word.
            Read-only by design.
          </footer>
        </div>
        <Suspense fallback={null}>
          <CommandPalette
            open={paletteOpen}
            onOpenChange={setPaletteOpen}
            onNavigate={navigate}
            onNewConversation={newConversation}
            onAsk={(q) => sendQuestion(q, "text")}
            onCheckSystems={() => {
              refreshSystems();
              navigate("systems");
            }}
            onLoadSamples={loadSamples}
            onRemoveSamples={removeSamples}
            onSyncGitHub={syncGitHub}
            sampleLoaded={sampleLoaded}
            githubConnected={status?.github_connected ?? false}
          />
          <WhyDialog
            citationId={whyCitationId}
            onClose={() => setWhyCitationId(null)}
          />
          <LoginDialog
            open={loginOpen}
            onSuccess={() => {
              setLoginOpen(false);
              toast.success("Logged in.");
              refreshStatus();
            }}
            onCancel={() => setLoginOpen(false)}
          />
        </Suspense>
        <Toaster richColors position="top-center" />
      </TooltipProvider>
    </ThemeProvider>
  );
}
