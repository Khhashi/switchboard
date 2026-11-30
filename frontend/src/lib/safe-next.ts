/** Only paths inside the app are allowed as a post-login destination (no open redirect). */
export function safeNext(next: string | null): string {
  return next && /^\/app(\/[\w-]+)*\/?$/.test(next) ? next : "/app";
}
