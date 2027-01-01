import { useRef, useState } from "react";
import { Pause, Play, Quote } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Citation, ThreadMessage } from "@/lib/types";

interface MessagesProps {
  messages: ThreadMessage[];
  sending: boolean;
  onOpenCitation: (citationId: string) => void;
}

function AudioButton({ base64, mime }: { base64: string; mime: string }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);

  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (playing) {
      audio.pause();
      setPlaying(false);
    } else {
      void audio.play();
      setPlaying(true);
    }
  };

  return (
    <>
      <audio
        ref={audioRef}
        src={`data:${mime};base64,${base64}`}
        onEnded={() => setPlaying(false)}
        className="hidden"
      />
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={toggle}
        aria-label={playing ? "Pause spoken answer" : "Play spoken answer"}
        className="min-h-9"
      >
        {playing ? (
          <Pause className="size-4" aria-hidden />
        ) : (
          <Play className="size-4" aria-hidden />
        )}
        {playing ? "Pause" : "Listen"}
      </Button>
    </>
  );
}

function CitationButton({
  citation,
  onOpen,
}: {
  citation: Citation;
  onOpen: (id: string) => void;
}) {
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={() => onOpen(citation.citation_id)}
      className="min-h-9 max-w-full min-w-0 justify-start gap-1.5 text-left"
    >
      <Quote className="size-3.5 shrink-0 text-gold" aria-hidden />
      <span className="shrink-0 font-semibold">Source {citation.n}</span>
      <span className="min-w-0 truncate text-muted-foreground">
        {citation.title}
      </span>
    </Button>
  );
}

export function Messages({ messages, sending, onOpenCitation }: MessagesProps) {
  return (
    <div className="space-y-5" aria-live="polite">
      {messages.map((m) => {
        if (m.role === "user") {
          return (
            <div key={m.id} className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-br-md bg-secondary px-4 py-3 text-[0.95rem] leading-relaxed">
                {m.content}
              </div>
            </div>
          );
        }
        return (
          <div key={m.id} className="space-y-3">
            <p className="whitespace-pre-wrap break-words text-[0.95rem] leading-relaxed">
              {m.content}
            </p>
            {m.citations.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {m.citations.map((c) => (
                  <CitationButton
                    key={c.citation_id}
                    citation={c}
                    onOpen={onOpenCitation}
                  />
                ))}
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                variant={m.grounded ? "secondary" : "destructive"}
                className="font-medium"
              >
                {m.grounded ? "Cited" : "No evidence"}
              </Badge>
              {m.audioBase64 && (
                <AudioButton
                  base64={m.audioBase64}
                  mime={m.audioMime ?? "audio/mpeg"}
                />
              )}
            </div>
          </div>
        );
      })}
      {sending && (
        <div
          className="space-y-2"
          role="status"
          aria-label="VoiceOps is answering"
        >
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-4/5" />
          <Skeleton className="h-4 w-3/5" />
        </div>
      )}
    </div>
  );
}
