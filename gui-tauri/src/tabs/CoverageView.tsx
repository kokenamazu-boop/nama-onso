import { useEffect, useRef, useState } from "react";
import * as api from "../lib/api";
import { coverageCounts, coverageEntries, coverageTarget, type CoverageReport } from "../lib/coverage";
import { errorText } from "../lib/format";

type Status = { text: string; error: boolean };

type CoverageViewProps = {
  /** The material folder the DB tab currently has open. */
  folder: string;
  isActive: boolean;
};

/**
 * Stage 3: the tkinter "カバレッジ" view as a sub-view inside the DB tab
 * (same sub-tab pattern as the wave tab's batch view). Judging and counting
 * stay in `coverage.py`; the sidecar returns `coverage.report` unchanged.
 */
export function CoverageView({ folder, isActive }: CoverageViewProps) {
  const [target, setTarget] = useState("");
  const [report, setReport] = useState<CoverageReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<Status>({ text: "", error: false });
  const seq = useRef(0);

  async function load() {
    const dir = folder.trim();
    if (!dir) {
      setReport(null);
      setBusy(false);
      setStatus({ text: "音素DBタブで素材集フォルダを開いてください。", error: false });
      return;
    }
    const token = seq.current + 1;
    seq.current = token;
    setBusy(true);
    try {
      const data = await api.call<CoverageReport>("coverage.report", {
        folder: dir,
        target: target.trim(),
      });
      if (token !== seq.current) return;
      setReport(data);
      setStatus({
        text: `素材集 ${data.banks} / 候補 ${data.candidates} / 発音 ${data.distinct} 種`,
        error: false,
      });
    } catch (reason) {
      if (token !== seq.current) return;
      setReport(null);
      setStatus({ text: `カバレッジを読めません: ${errorText(reason)}`, error: true });
    } finally {
      if (token === seq.current) setBusy(false);
    }
  }

  // Reload when the folder changes (DB tab) or when the target text settles.
  useEffect(() => {
    if (!isActive) return;
    const id = window.setTimeout(() => void load(), 250);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [folder, target, isActive]);

  const entries = report ? coverageEntries(report) : [];
  const counts = report ? coverageCounts(report) : null;
  const targetInfo = report ? coverageTarget(report) : null;
  const single = report ? new Set(report.single) : new Set<string>();

  return (
    <div className="coverage-view">
      <div className="batch-toolbar">
        <span className="batch-folder" title={folder}>
          {folder || "素材集フォルダ未選択"}
        </span>
        <label className="field grow">
          <span>目標テキスト</span>
          <input
            value={target}
            onChange={(event) => setTarget(event.target.value)}
            placeholder="歌詞（かな）を入れると足りないモーラを表示"
            spellCheck={false}
          />
        </label>
        <button className="btn" onClick={() => void load()} disabled={busy}>
          更新
        </button>
        <span className={`status${status.error ? " error" : ""}`}>
          {busy ? <span className="spinner" aria-hidden="true" /> : null}
          {status.text}
        </span>
      </div>

      <div className="batch-main">
        <section className="batch-list-wrap">
          <div className="coverage-head">
            <span>音</span>
            <span>所持</span>
            <span>件数</span>
            <span>音程幅</span>
            <span>長さ(ms)</span>
          </div>
          <div className="batch-list">
            {entries.length === 0 ? (
              <div className="unit-empty">
                {report ? "候補がありません。" : "素材集フォルダを開くと一覧します。"}
              </div>
            ) : (
              entries.map((entry) => (
                <div className="coverage-row" key={entry.name}>
                  <span className="coverage-mora">{entry.name}</span>
                  <span className="coverage-state present">
                    ある{single.has(entry.name) ? "・1件" : ""}
                  </span>
                  <span className="coverage-count">{entry.count}</span>
                  <span className="coverage-count">{entry.pitch_spread.toFixed(1)}</span>
                  <span className="coverage-count">
                    {entry.len_min_ms}..{entry.len_max_ms}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>

        <aside className="batch-side">
          <div className="side-label">要約</div>
          <div className="batch-summary">
            {report && counts ? (
              <>
                <div>
                  <span>素材集</span>
                  <b>{report.banks}</b>
                </div>
                <div>
                  <span>候補</span>
                  <b>{report.candidates}</b>
                </div>
                <div>
                  <span>発音</span>
                  <b>{report.distinct} 種</b>
                </div>
                <div>
                  <span>2件以上</span>
                  <b>{counts.two_plus} 種</b>
                </div>
                <div>
                  <span>音程が2半音以上</span>
                  <b>{counts.spread} 種</b>
                </div>
                <div>
                  <span>音程と長さの両方</span>
                  <b>{counts.both} 種</b>
                </div>
                <div>
                  <span>1件だけ</span>
                  <b>
                    {report.single.length} 種 {report.single.join(" ")}
                  </b>
                </div>
              </>
            ) : (
              <div className="muted">読み込むと表示します。</div>
            )}
          </div>

          {targetInfo ? (
            <>
              <div className="side-label">目標の歌詞</div>
              <div className="coverage-target">
                {targetInfo.covered}/{targetInfo.wanted} 音が揃っています。
              </div>
              <div className="side-label">足りないモーラ</div>
              <div className="coverage-missing">
                {targetInfo.missing.length ? targetInfo.missing.join(" ") : "なし"}
              </div>
            </>
          ) : (
            <p className="note muted">
              目標テキストが空のときは、所持状況と要約だけを出します。
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
