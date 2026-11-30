import { describe, expect, it } from "vitest";

import { duration, isGithubRepoUrl, timeAgo } from "./utils";

describe("isGithubRepoUrl", () => {
  it.each(["https://github.com/vercel/next.js", "https://github.com/a/b/", "https://www.github.com/octo-org/repo_1"])("accepts %s", (u) =>
    expect(isGithubRepoUrl(u)).toBe(true),
  );
  it.each([
    "http://github.com/a/b",
    "https://github.com.evil.com/a/b",
    "https://user:pw@github.com/a/b",
    "https://github.com/a",
    "https://github.com/a/b/tree/main",
    "https://github.com/a/b?x=1",
    "https://169.254.169.254/a/b",
    "javascript:alert(1)",
    "not a url",
  ])("rejects %s", (u) => expect(isGithubRepoUrl(u)).toBe(false));
});

describe("time helpers", () => {
  const now = new Date("2026-01-01T12:00:00Z");
  it("formats relative time", () => {
    expect(timeAgo("2026-01-01T11:59:30Z", now)).toBe("just now");
    expect(timeAgo("2026-01-01T11:30:00Z", now)).toBe("30m ago");
    expect(timeAgo("2026-01-01T09:00:00Z", now)).toBe("3h ago");
    expect(timeAgo(null, now)).toBe("—");
  });
  it("formats durations", () => {
    expect(duration("2026-01-01T00:00:00Z", "2026-01-01T00:01:05Z")).toBe("1m 5s");
    expect(duration(null, null)).toBe("—");
  });
});
