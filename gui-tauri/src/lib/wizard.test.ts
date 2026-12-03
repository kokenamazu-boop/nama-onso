import { describe, expect, it } from "vitest";
import {
  hasSeenWizard,
  markWizardSeen,
  WIZARD_KEY,
  WIZARD_STEPS,
} from "./wizard";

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

describe("hasSeenWizard / markWizardSeen", () => {
  it("shows on a fresh install and stays hidden after marking", () => {
    const storage = memoryStorage();
    expect(hasSeenWizard(storage)).toBe(false);
    markWizardSeen(storage);
    expect(storage.dump()[WIZARD_KEY]).toBe("1");
    expect(hasSeenWizard(storage)).toBe(true);
  });

  it("treats a stored value other than 1 as unseen", () => {
    expect(hasSeenWizard(memoryStorage({ [WIZARD_KEY]: "yes" }))).toBe(false);
  });

  it("survives storage that throws", () => {
    const broken = {
      getItem: () => {
        throw new Error("disabled");
      },
      setItem: () => {
        throw new Error("disabled");
      },
    };
    expect(hasSeenWizard(broken)).toBe(false);
    expect(() => markWizardSeen(broken)).not.toThrow();
  });
});

describe("WIZARD_STEPS", () => {
  it("walks material → waveform → db → curation", () => {
    expect(WIZARD_STEPS.map((step) => step.tab)).toEqual([
      "wave",
      "wave",
      "db",
      "curate",
    ]);
  });

  it("gives every step a title, a tab label and at least one point", () => {
    for (const step of WIZARD_STEPS) {
      expect(step.title.trim()).not.toBe("");
      expect(step.tabLabel.trim()).not.toBe("");
      expect(step.points.length).toBeGreaterThan(0);
    }
  });
});
