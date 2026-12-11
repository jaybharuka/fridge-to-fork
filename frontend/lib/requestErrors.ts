// Friendly wording for the three refusals the backend can send on purpose
// (scan_guard.py). Everything else keeps the caller's own generic message.
const BY_STATUS: Record<number, string> = {
  429: "You've made a lot of requests in a short time. Please wait a few minutes and try again.",
  503: "We're busy right now. Please try again in a minute.",
  413: 'That upload is too large. Try a smaller photo.',
};

export class HttpError extends Error {
  readonly status: number;
  constructor(status: number) {
    super(`Server error: ${status}`);
    this.status = status;
  }
}

export function errorMessage(err: unknown, generic: string): string {
  return (err instanceof HttpError && BY_STATUS[err.status]) || generic;
}
