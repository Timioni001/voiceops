import { useEffect, useState } from "react";
import { ExternalLink } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, formatTime } from "@/lib/api";
import type { CitationDetail } from "@/lib/types";

interface WhyDialogProps {
  citationId: string | null;
  onClose: () => void;
}

export function WhyDialog({ citationId, onClose }: WhyDialogProps) {
  const [detail, setDetail] = useState<CitationDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Load when the dialog opens with a new citation.
  const open = citationId !== null;

  useEffect(() => {
    if (!open || !citationId) return;
    let cancelled = false;
    setDetail(null);
    setError(null);
    setLoading(true);
    api
      .citation(citationId)
      .then((d) => {
        if (!cancelled) setDetail(d);
      })
      .catch((e: unknown) => {
        if (!cancelled)
          setError(
            e instanceof ApiError ? e.message : "Could not load the source.",
          );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, citationId]);

  const close = () => {
    setDetail(null);
    setError(null);
    setLoading(false);
    onClose();
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && close()}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Source for this answer</DialogTitle>
          <DialogDescription>
            The exact event this claim comes from. VoiceOps quotes sources word
            for word.
          </DialogDescription>
        </DialogHeader>
        {loading && (
          <div className="space-y-2">
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        )}
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {detail && (
          <div className="space-y-3">
            <p className="font-semibold leading-snug">{detail.title}</p>
            <p className="text-sm text-muted-foreground">
              Source: {detail.source} · Event:{" "}
              <span className="font-mono text-xs">{detail.event_id}</span>
              {detail.event_time ? ` · ${formatTime(detail.event_time)}` : ""}
            </p>
            {detail.url && (
              <p>
                <a
                  href={detail.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-sm font-medium text-gold hover:underline"
                >
                  Open the source{" "}
                  <ExternalLink className="size-3.5" aria-hidden />
                </a>
              </p>
            )}
            {detail.warning && (
              <Alert variant="destructive">
                <AlertDescription>{detail.warning}</AlertDescription>
              </Alert>
            )}
            {detail.event_text ? (
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-xl border border-border bg-muted p-4 font-mono text-[0.82rem] leading-relaxed">
                {detail.event_text}
              </pre>
            ) : (
              <p className="text-sm text-muted-foreground">
                Source text is no longer available.
              </p>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

interface LoginDialogProps {
  open: boolean;
  onSuccess: () => void;
  onCancel: () => void;
}

export function LoginDialog({ open, onSuccess, onCancel }: LoginDialogProps) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  const submit = () => {
    if (!password || busy) return;
    setBusy(true);
    setError(false);
    api
      .login(password)
      .then(() => {
        setPassword("");
        onSuccess();
      })
      .catch(() => {
        setError(true);
        setBusy(false);
      });
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onCancel()}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Log in to VoiceOps</DialogTitle>
          <DialogDescription>
            This workspace is protected by an access password.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <label className="sr-only" htmlFor="login-password">
            Access password
          </label>
          <Input
            id="login-password"
            type="password"
            placeholder="Access password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") submit();
            }}
            aria-invalid={error}
          />
          {error && (
            <p role="alert" className="text-sm font-medium text-destructive">
              Incorrect password. Try again.
            </p>
          )}
          <Button
            onClick={submit}
            disabled={!password || busy}
            className="w-full min-h-11 bg-primary text-primary-foreground hover:bg-primary/90"
          >
            {busy ? "Logging in…" : "Log in"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
