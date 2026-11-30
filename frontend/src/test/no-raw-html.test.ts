import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : /\.(tsx?|jsx?)$/.test(name) && !/\.test\./.test(name) ? [p] : [];
  });
}

describe("frontend rendering safety", () => {
  it("never renders raw HTML (repository content is untrusted)", () => {
    const offenders = walk(join(__dirname, "..")).filter((f) => {
      const src = readFileSync(f, "utf8");
      // demo-data contains vulnerable *sample code as strings*, which is allowed
      // One allowed exception: the static theme boot script in the root layout.
      const cleaned = src.replace(/dangerouslySetInnerHTML=\{\{ __html: THEME_BOOT \}\}/g, "");
      return /dangerouslySetInnerHTML\s*=/.test(cleaned.replace(/`[\s\S]*?`|"(?:[^"\\]|\\.)*"/g, ""));
    });
    expect(offenders).toEqual([]);
  });
});
