import { useCallback, useEffect, useRef, useState } from "react";
import { Mic, Send, Square } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api, ApiError } from "@/lib/api";

interface ComposerProps {
  onAsk: (question: string, inputType: "text" | "voice") => void;
  speak: boolean;
  onSpeakChange: (speak: boolean) => void;
  sending: boolean;
  inputRef: React.RefObject<HTMLTextAreaElement | null>;
}

function formatRec(ms: number): string {
  const s = Math.floor(ms / 1000);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

export function Composer({
  onAsk,
  speak,
  onSpeakChange,
  sending,
  inputRef,
}: ComposerProps) {
  const [value, setValue] = useState("");
  const [recording, setRecording] = useState(false);
  const [recElapsed, setRecElapsed] = useState(0);
  const [heard, setHeard] = useState<string | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const recStartRef = useRef(0);
  const recTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (recTimerRef.current !== null)
        window.clearInterval(recTimerRef.current);
    };
  }, []);

  const submit = useCallback(() => {
    const q = value.trim();
    if (!q || sending) return;
    setValue("");
    onAsk(q, "text");
  }, [value, sending, onAsk]);

  const stopRecording = useCallback(() => {
    const mr = mediaRecorderRef.current;
    if (mr && mr.state === "recording") mr.stop();
  }, []);

  const startRecording = useCallback(() => {
    if (!navigator.mediaDevices?.getUserMedia) {
      toast.error("Voice recording is not available in this browser.");
      return;
    }
    navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then((stream) => {
        chunksRef.current = [];
        const mr = new MediaRecorder(stream);
        mediaRecorderRef.current = mr;
        mr.ondataavailable = (e) => {
          if (e.data.size) chunksRef.current.push(e.data);
        };
        mr.onstop = () => {
          stream.getTracks().forEach((t) => t.stop());
          if (recTimerRef.current !== null)
            window.clearInterval(recTimerRef.current);
          setRecording(false);
          const blob = new Blob(chunksRef.current, {
            type: mr.mimeType || "audio/webm",
          });
          if (!blob.size) {
            toast.error("No audio was recorded. Try again.");
            return;
          }
          api
            .transcribe(blob)
            .then((d) => {
              const text = (d.transcript || "").trim();
              if (!text) {
                toast.error("Nothing was heard. Please try again.");
                return;
              }
              setHeard(text);
              onAsk(text, "voice");
              window.setTimeout(() => setHeard(null), 6000);
            })
            .catch((e: unknown) => {
              toast.error(
                e instanceof ApiError
                  ? e.message
                  : "Transcription failed. Try again.",
              );
            });
        };
        mr.start();
        recStartRef.current = Date.now();
        setRecElapsed(0);
        setRecording(true);
        recTimerRef.current = window.setInterval(() => {
          setRecElapsed(Date.now() - recStartRef.current);
        }, 250);
      })
      .catch(() => {
        toast.error(
          "Microphone access was denied. Allow the microphone and try again.",
        );
      });
  }, [onAsk]);

  return (
    <div className="space-y-2">
      {recording && (
        <div
          role="status"
          className="flex min-h-11 items-center gap-3 rounded-xl border border-gold/40 bg-gold/10 px-4 text-sm"
        >
          <span
            className="size-2.5 animate-pulse rounded-full bg-gold"
            aria-hidden
          />
          <span className="font-mono font-medium">Recording</span>
          <span className="font-mono tabular-nums text-muted-foreground">
            {formatRec(recElapsed)}
          </span>
          <span className="hidden text-muted-foreground sm:inline">
            Speak clearly, then press Stop.
          </span>
          <Button
            size="sm"
            onClick={stopRecording}
            className="ml-auto min-h-9 bg-primary text-primary-foreground hover:bg-primary/90"
          >
            <Square className="size-4" aria-hidden /> Stop
          </Button>
        </div>
      )}
      {heard && !recording && (
        <p
          role="status"
          className="rounded-xl border border-border bg-card px-4 py-2.5 text-sm text-muted-foreground"
        >
          <span className="font-mono font-medium text-foreground">Heard: </span>
          {heard}
        </p>
      )}
      <div className="rounded-2xl border border-border bg-card p-2 shadow-sm focus-within:border-ring focus-within:ring-2 focus-within:ring-ring/40">
        <label className="sr-only" htmlFor="question-input">
          Ask about your systems
        </label>
        <Textarea
          id="question-input"
          ref={inputRef}
          rows={2}
          maxLength={2000}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder="Ask what changed, or whether a site is up…"
          className="min-h-14 resize-none border-0 bg-transparent text-base shadow-none focus-visible:ring-0"
        />
        <div className="flex items-center gap-2 px-1 pb-1">
          <Button
            type="button"
            variant={recording ? "destructive" : "outline"}
            size="icon"
            onClick={recording ? stopRecording : startRecording}
            aria-label={
              recording ? "Stop recording" : "Record a voice question"
            }
            aria-pressed={recording}
            className="size-11 shrink-0 rounded-full"
          >
            <Mic className="size-5" aria-hidden />
          </Button>
          <Button
            type="button"
            variant={speak ? "secondary" : "ghost"}
            size="sm"
            onClick={() => onSpeakChange(!speak)}
            aria-pressed={speak}
            className="min-h-11"
          >
            Speak answer
          </Button>
          <Button
            type="button"
            size="sm"
            onClick={submit}
            disabled={!value.trim() || sending}
            className="ml-auto min-h-11 bg-primary px-5 text-primary-foreground hover:bg-primary/90"
          >
            <Send className="size-4" aria-hidden /> Send
          </Button>
        </div>
      </div>
    </div>
  );
}
