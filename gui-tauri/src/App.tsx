import { useEffect, useState } from "react";
import * as api from "./lib/api";
import { Wizard } from "./components/Wizard";
import AlchemyTab from "./tabs/AlchemyTab";
import CurateTab from "./tabs/CurateTab";
import DbTab from "./tabs/DbTab";
import WaveTab from "./tabs/WaveTab";
import type { Theme, WaveOpenRequest } from "./lib/types";
import { hasSeenWizard, markWizardSeen } from "./lib/wizard";

const THEME_KEY = "nama.onso.theme";
type Tab = "wave" | "db" | "curate" | "alchemy";

function initialTheme(): Theme {
  return localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light";
}

function firstRunWizard(): boolean {
  if (hasSeenWizard(localStorage)) return false;
  // Closing the guide (or the app) at any point counts as seen; Help reopens it.
  markWizardSeen(localStorage);
  return true;
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [tab, setTab] = useState<Tab>("wave");
  const [waveRequest, setWaveRequest] = useState<WaveOpenRequest | null>(null);
  const [wizardOpen, setWizardOpen] = useState(firstRunWizard);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  useEffect(() => {
    let disposed = false;
    let unlisten: (() => void) | undefined;
    void api.watchSidecarStatus().then((fn) => {
      if (disposed) fn();
      else unlisten = fn;
    });
    return () => {
      disposed = true;
      unlisten?.();
    };
  }, []);

  const openInWave = (request: WaveOpenRequest) => {
    setWaveRequest({ ...request, token: Date.now() });
    setTab("wave");
  };

  return (
    <div className="shell">
      <header className="shell-head">
        <div className="shell-brand">
          <span className="shell-mark">音</span>
          <span className="shell-title">なま音素</span>
        </div>
        <nav className="shell-tabs" aria-label="画面">
          <button
            className={`shell-tab${tab === "wave" ? " active" : ""}`}
            onClick={() => setTab("wave")}
            aria-current={tab === "wave" ? "page" : undefined}
          >
            波形
          </button>
          <button
            className={`shell-tab${tab === "db" ? " active" : ""}`}
            onClick={() => setTab("db")}
            aria-current={tab === "db" ? "page" : undefined}
          >
            音素DB
          </button>
          <button
            className={`shell-tab${tab === "curate" ? " active" : ""}`}
            onClick={() => setTab("curate")}
            aria-current={tab === "curate" ? "page" : undefined}
          >
            音素の選抜
          </button>
          <button
            className={`shell-tab${tab === "alchemy" ? " active" : ""}`}
            onClick={() => setTab("alchemy")}
            aria-current={tab === "alchemy" ? "page" : undefined}
          >
            音素錬成
          </button>
        </nav>
        <div className="theme-switch" role="group" aria-label="テーマ">
          <button
            className={theme === "light" ? "active" : ""}
            onClick={() => setTheme("light")}
            aria-pressed={theme === "light"}
          >
            ライト
          </button>
          <button
            className={theme === "dark" ? "active" : ""}
            onClick={() => setTheme("dark")}
            aria-pressed={theme === "dark"}
          >
            ダーク
          </button>
        </div>
        <button
          className="btn small shell-help"
          onClick={() => setWizardOpen(true)}
          title="はじめての案内を開く"
        >
          ヘルプ
        </button>
      </header>

      <main className="shell-body">
        <div className="tab-host" hidden={tab !== "wave"}>
          <WaveTab isActive={tab === "wave"} request={waveRequest} theme={theme} />
        </div>
        <div className="tab-host" hidden={tab !== "db"}>
          <DbTab isActive={tab === "db"} onOpenWave={openInWave} />
        </div>
        <div className="tab-host" hidden={tab !== "curate"}>
          <CurateTab isActive={tab === "curate"} />
        </div>
        <div className="tab-host" hidden={tab !== "alchemy"}>
          <AlchemyTab isActive={tab === "alchemy"} />
        </div>
      </main>

      {wizardOpen ? <Wizard onClose={() => setWizardOpen(false)} /> : null}
    </div>
  );
}
