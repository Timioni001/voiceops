import { useEffect, useState } from "react";
import { Search, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, formatTime } from "@/lib/api";
import type { Conversation } from "@/lib/types";

interface HistoryViewProps {
  onOpenConversation: (id: string) => void;
}

export function HistoryView({ onOpenConversation }: HistoryViewProps) {
  const [search, setSearch] = useState("");
  const [conversations, setConversations] = useState<Conversation[] | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const t = window.setTimeout(() => {
      api
        .conversations(search.trim() || undefined)
        .then((d) => {
          if (!cancelled) {
            setConversations(d.conversations);
            setError(null);
          }
        })
        .catch((e: unknown) => {
          if (!cancelled)
            setError(
              e instanceof ApiError ? e.message : "Could not load history.",
            );
        });
    }, 300);
    return () => {
      cancelled = true;
      window.clearTimeout(t);
    };
  }, [search]);

  const remove = (id: string) => {
    api
      .deleteConversation(id)
      .then(() =>
        setConversations((cs) =>
          (cs ?? []).filter((c) => c.conversation_id !== id),
        ),
      )
      .catch((e: unknown) => {
        toast.error(
          e instanceof ApiError
            ? e.message
            : "Could not delete that conversation.",
        );
      });
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-4xl text-foreground sm:text-5xl">
          History
        </h1>
        <p className="mt-2 max-w-2xl text-muted-foreground">
          Reopen any conversation to see its answers and citations again.
        </p>
      </div>
      <label className="sr-only" htmlFor="history-search">
        Search conversations
      </label>
      <div className="relative">
        <Search
          className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden
        />
        <Input
          id="history-search"
          type="search"
          placeholder="Search conversations"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="min-h-12 rounded-full bg-card pr-4 pl-11"
        />
      </div>
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <div className="space-y-2">
        {conversations === null ? (
          <>
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </>
        ) : conversations.length === 0 ? (
          <Card>
            <CardContent className="p-5 text-sm text-muted-foreground">
              {search.trim()
                ? "No conversations match that search. Try different words."
                : "No conversations yet. Ask your first question."}
            </CardContent>
          </Card>
        ) : (
          conversations.map((c) => (
            <Card key={c.conversation_id}>
              <CardContent className="flex items-center gap-3 p-4">
                <button
                  type="button"
                  onClick={() => onOpenConversation(c.conversation_id)}
                  className="min-w-0 flex-1 rounded-lg text-left"
                >
                  <p className="truncate font-semibold leading-snug">
                    {c.title}
                  </p>
                  <p className="mt-0.5 text-sm text-muted-foreground">
                    {formatTime(c.updated_at)} · {c.message_count} messages
                  </p>
                </button>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => remove(c.conversation_id)}
                  aria-label={`Delete conversation ${c.title}`}
                  className="size-11 shrink-0 text-muted-foreground hover:text-destructive"
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </CardContent>
            </Card>
          ))
        )}
      </div>
    </div>
  );
}
