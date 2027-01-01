import { useEffect } from "react";
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  Clock,
  Database,
  GitBranch,
  MessageSquare,
  Plus,
  RefreshCw,
  ScrollText,
  Trash2,
} from "lucide-react";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import type { View } from "@/components/layout";

export interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onNavigate: (view: View) => void;
  onNewConversation: () => void;
  onAsk: (question: string) => void;
  onCheckSystems: () => void;
  onLoadSamples: () => void;
  onRemoveSamples: () => void;
  onSyncGitHub: () => void;
  sampleLoaded: boolean;
  githubConnected: boolean;
}

const SAMPLE_QUESTIONS = [
  "What changed in production today?",
  "Is the Sample Site up right now?",
  "What broke last?",
];

interface PaletteAction {
  id: string;
  label: string;
  hint?: string;
  icon: LucideIcon;
  run: () => void;
}

export function CommandPalette(props: CommandPaletteProps) {
  const { open, onOpenChange } = props;

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        onOpenChange(!open);
      }
    };
    document.addEventListener("keydown", down);
    return () => document.removeEventListener("keydown", down);
  }, [open, onOpenChange]);

  const actions: PaletteAction[] = [
    {
      id: "nav-ask",
      label: "Go to Ask",
      icon: MessageSquare,
      run: () => props.onNavigate("ask"),
    },
    {
      id: "nav-systems",
      label: "Go to Systems",
      icon: Activity,
      run: () => props.onNavigate("systems"),
    },
    {
      id: "nav-history",
      label: "Go to History",
      icon: Clock,
      run: () => props.onNavigate("history"),
    },
    {
      id: "nav-activity",
      label: "Go to Activity",
      icon: ScrollText,
      run: () => props.onNavigate("activity"),
    },
    {
      id: "new",
      label: "Start a new conversation",
      icon: Plus,
      run: props.onNewConversation,
    },
    {
      id: "check",
      label: "Check all systems now",
      hint: "Fresh health checks",
      icon: RefreshCw,
      run: props.onCheckSystems,
    },
    ...(props.githubConnected
      ? [
          {
            id: "gh-sync",
            label: "Sync commits from GitHub",
            hint: "Connected account",
            icon: GitBranch,
            run: props.onSyncGitHub,
          },
        ]
      : []),
    ...(props.sampleLoaded
      ? [
          {
            id: "samples-remove",
            label: "Remove sample data",
            hint: "Back to an empty workspace",
            icon: Trash2,
            run: props.onRemoveSamples,
          },
        ]
      : [
          {
            id: "samples-load",
            label: "Load sample data",
            hint: "Try VoiceOps with fictional events",
            icon: Database,
            run: props.onLoadSamples,
          },
        ]),
  ];

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="gap-0 overflow-hidden p-0 sm:max-w-lg"
        aria-label="Command palette"
      >
        <DialogTitle className="sr-only">Command palette</DialogTitle>
        <Command label="Actions">
          <CommandInput placeholder="Type a command or search…" />
          <CommandList>
            <CommandEmpty>No results. Try “systems” or “ask”.</CommandEmpty>
            <CommandGroup heading="Actions">
              {actions.map((a) => (
                <CommandItem
                  key={a.id}
                  value={a.label}
                  onSelect={() => {
                    onOpenChange(false);
                    a.run();
                  }}
                >
                  <a.icon className="size-4" aria-hidden />
                  <span>{a.label}</span>
                  {a.hint ? (
                    <span className="ml-auto text-xs text-muted-foreground">
                      {a.hint}
                    </span>
                  ) : null}
                </CommandItem>
              ))}
            </CommandGroup>
            <CommandGroup heading="Ask a question">
              {SAMPLE_QUESTIONS.map((q) => (
                <CommandItem
                  key={q}
                  value={q}
                  onSelect={() => {
                    onOpenChange(false);
                    props.onAsk(q);
                  }}
                >
                  <MessageSquare className="size-4" aria-hidden />
                  <span>{q}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  );
}
