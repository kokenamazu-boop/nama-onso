import { describe, expect, it } from "vitest";
import {
  existingRecent,
  pushRecent,
  readRecent,
  RECENT_LIMIT,
  recordRecent,
  writeRecent,
} from "./recent";

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
    dump: () => Object.fromEntries(data),
  };
}

describe("pushRecent", () => {
  it("adds a new folder at the front", () => {
    expect(pushRecent(["C:\\a"], "C:\\b")).toEqual(["C:\\b", "C:\\a"]);
  });

  it("promotes a duplicate instead of adding it twice", () => {
    expect(pushRecent(["C:\\a", "C:\\b"], "C:\\b")).toEqual(["C:\\b", "C:\\a"]);
  });

  it("treats separators and case as the same folder", () => {
    expect(pushRecent(["C:\\Work\\Takes"], "c:/work/takes/")).toEqual(["c:/work/takes/"]);
  });

  it("keeps the newest ends and drops past the limit", () => {
    const list = Array.from({ length: RECENT_LIMIT }, (_, index) => `C:\\f${index}`);
    const next = pushRecent(list, "C:\\new");
    expect(next).toHaveLength(RECENT_LIMIT);
    expect(next[0]).toBe("C:\\new");
    expect(next).not.toContain(`C:\\f${RECENT_LIMIT - 1}`);
  });

  it("ignores blank input", () => {
    expect(pushRecent(["C:\\a"], "   ")).toEqual(["C:\\a"]);
  });
});

describe("readRecent / recordRecent", () => {
  it("round-trips through storage and keeps order", () => {
    const storage = memoryStorage();
    recordRecent(storage, "db", "C:\\a");
    recordRecent(storage, "db", "C:\\b");
    expect(readRecent(storage, "db")).toEqual(["C:\\b", "C:\\a"]);
  });

  it("keeps roles separate", () => {
    const storage = memoryStorage();
    recordRecent(storage, "db", "C:\\a");
    recordRecent(storage, "batch", "C:\\b");
    expect(readRecent(storage, "db")).toEqual(["C:\\a"]);
    expect(readRecent(storage, "batch")).toEqual(["C:\\b"]);
  });

  it("survives broken JSON", () => {
    const storage = memoryStorage({ "nama.onso.recent.db": "{not json" });
    expect(readRecent(storage, "db")).toEqual([]);
  });

  it("cleans duplicates and caps old stored lists", () => {
    const storage = memoryStorage();
    const list = Array.from({ length: RECENT_LIMIT + 3 }, (_, index) => `C:\\f${index}`);
    writeRecent(storage, "db", [list[0], ...list, list[0]]);
    const read = readRecent(storage, "db");
    expect(read).toHaveLength(RECENT_LIMIT);
    expect(read[0]).toBe("C:\\f0");
    expect(read).not.toContain(`C:\\f${RECENT_LIMIT}`);
  });
});

describe("existingRecent", () => {
  it("keeps only folders that exist, in order", async () => {
    const found = new Set(["C:\\a", "C:\\c"]);
    await expect(
      existingRecent(["C:\\a", "C:\\b", "C:\\c"], (path) => found.has(path)),
    ).resolves.toEqual(["C:\\a", "C:\\c"]);
  });

  it("treats a throwing check as missing", async () => {
    await expect(
      existingRecent(["C:\\a", "C:\\b"], (path) => {
        if (path === "C:\\b") throw new Error("gone");
        return true;
      }),
    ).resolves.toEqual(["C:\\a"]);
  });
});
