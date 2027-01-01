import {
  Activity,
  Clock,
  MessageSquare,
  Plus,
  ScrollText,
  Search,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/brand";
import { cn } from "cn";

export type View = "ask" | "systems" | "history" | "activity";

const NAV_ITEMS: Array<{
  view: View;
  label: string;
  icon: typeof MessageSquare;
}> = [
  { view: "ask", label: "Ask", icon: MessageSquare },
  { view: "systems", label: "Systems", icon: Activity },
  { view: "history", label: "History", icon: Clock },
  { view: "activity", label: "Activity", icon: ScrollText },
];

interface TopBarProps {
  view: View;
  onNavigate: (view: View) => void;
  onNewConversation: () => void;
  onOpenPalette: () => void;
  authEnabled: boolean;
  onLogin: () => void;
  onLogout: () => void;
}

export function TopBar({
  view,
  onNavigate,
  onNewConversation,
  onOpenPalette,
  authEnabled,
  onLogin,
  onLogout,
}: TopBarProps) {
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4 sm:px-6">
        <button
          type="button"
          onClick={() => onNavigate("ask")}
          className="flex min-h-11 items-center gap-2.5 rounded-lg"
          aria-label="VoiceOps home"
        >
          <LogoMark />
          <span className="font-display text-[1.35rem] text-foreground">
            VoiceOps
          </span>
        </button>

        <nav
          aria-label="Sections"
          className="ml-2 hidden items-center gap-1 md:flex"
        >
          {NAV_ITEMS.map((item) => (
            <Button
              key={item.view}
              variant={view === item.view ? "secondary" : "ghost"}
              size="sm"
              onClick={() => onNavigate(item.view)}
              aria-current={view === item.view ? "page" : undefined}
              className={cn(
                "min-h-9",
                view === item.view && "bg-secondary text-foreground",
              )}
            >
              <item.icon className="size-4" aria-hidden />
              {item.label}
            </Button>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={onOpenPalette}
            className="hidden min-h-9 gap-2 text-muted-foreground sm:flex"
            aria-label="Search ⌘K"
          >
            <Search className="size-4" aria-hidden />
            <span className="hidden lg:inline">Search</span>
            <kbd className="rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[0.65rem] text-muted-foreground">
              ⌘K
            </kbd>
          </Button>
          {authEnabled && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={onLogin}
                className="min-h-9"
              >
                Log in
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={onLogout}
                className="min-h-9"
              >
                Log out
              </Button>
            </>
          )}
          <Button size="sm" onClick={onNewConversation} className="min-h-9">
            <Plus className="size-4" aria-hidden />
            New
          </Button>
        </div>
      </div>
    </header>
  );
}

interface BottomNavProps {
  view: View;
  onNavigate: (view: View) => void;
}

/** Mobile bottom navigation: 44px+ touch targets, safe-area aware. */
export function BottomNav({ view, onNavigate }: BottomNavProps) {
  return (
    <nav
      aria-label="Sections"
      className="safe-bottom fixed inset-x-0 bottom-0 z-40 border-t border-border bg-background/95 backdrop-blur-md md:hidden"
    >
      <div className="grid grid-cols-4">
        {NAV_ITEMS.map((item) => {
          const active = view === item.view;
          return (
            <button
              key={item.view}
              type="button"
              onClick={() => onNavigate(item.view)}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex min-h-14 flex-col items-center justify-center gap-1 text-[0.68rem] font-medium",
                active ? "text-foreground" : "text-muted-foreground",
              )}
            >
              <item.icon className="size-5" aria-hidden />
              {item.label}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
