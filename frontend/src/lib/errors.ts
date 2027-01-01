import { toast } from "sonner";
import { ApiError } from "@/lib/api";

/** Show an API failure as a toast, preferring the server's own message. */
export function showApiError(e: unknown, fallback: string): void {
  toast.error(e instanceof ApiError ? e.message : fallback);
}
