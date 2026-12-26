import { describe, expect, it } from "vitest";
import {
  createRecoveryState,
  noteOpenedFolder,
  noteSidecarExit,
  takeReopenFolder,
  usesOpenIndex,
} from "./sidecarRecovery";

describe("sidecarRecovery", () => {
  it("reopens the last opened folder once after the sidecar exits", () => {
    const state = createRecoveryState();
    noteOpenedFolder(state, "C:\\takes");
    noteSidecarExit(state);

    expect(takeReopenFolder(state, "db.search")).toBe("C:\\takes");
    // The next call must not reopen again for the same exit.
    expect(takeReopenFolder(state, "db.search")).toBe("");
  });

  it("does nothing when the sidecar had no folder open", () => {
    const state = createRecoveryState();
    noteSidecarExit(state);
    expect(takeReopenFolder(state, "db.search")).toBe("");
  });

  it("ignores calls that do not use the open index", () => {
    const state = createRecoveryState();
    noteOpenedFolder(state, "C:\\takes");
    noteSidecarExit(state);

    expect(takeReopenFolder(state, "wave.open")).toBe("");
    // The pending reopen is still there for the first db.* call.
    expect(takeReopenFolder(state, "db.search")).toBe("C:\\takes");
  });

  it("does not intercept db.open and remembers the newly opened folder", () => {
    const state = createRecoveryState();
    noteOpenedFolder(state, "C:\\old");
    noteSidecarExit(state);

    expect(takeReopenFolder(state, "db.open")).toBe("");
    expect(state.reopenPending).toBe(true);
    noteOpenedFolder(state, "C:\\new");

    expect(state.reopenPending).toBe(false);
    expect(takeReopenFolder(state, "db.search")).toBe("");
    expect(state.folder).toBe("C:\\new");
  });

  it("tracks a new folder after db.build and reopens that one", () => {
    const state = createRecoveryState();
    noteOpenedFolder(state, "C:\\old");
    noteOpenedFolder(state, "C:\\built");
    noteSidecarExit(state);
    expect(takeReopenFolder(state, "db.rename")).toBe("C:\\built");
  });

  it("recognises db.* methods except db.open, and alchemy.*", () => {
    expect(usesOpenIndex("db.search")).toBe(true);
    expect(usesOpenIndex("db.rename")).toBe(true);
    expect(usesOpenIndex("db.open")).toBe(false);
    expect(usesOpenIndex("alchemy.candidates")).toBe(true);
    expect(usesOpenIndex("alchemy.preview")).toBe(true);
    expect(usesOpenIndex("alchemy.save")).toBe(true);
    expect(usesOpenIndex("wave.open")).toBe(false);
  });
});
