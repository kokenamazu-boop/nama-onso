import { useEffect, useState } from "react";
import { Modal } from "../components/Modal";
import { RecentFolders } from "../components/RecentFolders";
import * as api from "../lib/api";
import { batchProgressText, LYRICS_MODES, summarizeBatch, type BatchProgressInfo } from "../lib/batch";
import { chooseFolder } from "../lib/dialogs";
import { basename, errorText } from "../lib/format";
import { recordRecent } from "../lib/recent";
import type { BatchListResult, BatchRow, BatchRunResult } from "../lib/types";

type Status = { text: string; error: boolean };

/**
 * Stage 3: the tkinter "フォルダ一括処理" as a sub-view inside the wave tab
 * (B-3, no separate tab). The sidecar's `batch.run` is the only new method;
 * listing uses the same method with `list_only`.
 */
export function BatchView() {
  const [folder, setFolder] = useState("");
  const [files, setFiles] = useState<string[]>([]);
  const [force, setForce] = useState(false);
  const [lyricsMode, setLyricsMode] = useState<string>("auto");
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<BatchProgressInfo | null>(null);
  const [statuses, setStatuses] = useState<Record<string, string>>({});
  const [results, setResults] = useState<BatchRow[] | null>(null);
  const [report, setReport] = useState("");
  const [status, setStatus] = useState<Status>({ text: "", error: false });
  const [confirmForce, setConfirmForce] = useState(false);
  const [listError, setListError] = useState("");

  const busy = loading || running;
  const summary = results ? summarizeBatch(results) : null;

  // Per-file events from the sidecar (phase "batch").
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    void api
      .onProgress((data) => {
        if (data.phase !== "batch" || !data.total) return;
        setProgress({
          index: data.index ?? 0,
          total: data.total,
          file: data.file ?? "",
          status: data.status ?? "",
          stage: data.stage ?? "",
        });
        if (data.stage === "done" && data.file) {
          const name = data.file;
          const next = data.status ?? "";
          setStatuses((prev) => ({ ...prev, [name]: next }));
        }
      })
      .then((fn) => {
        unlisten = fn;
      });
    return () => unlisten?.();
  }, []);

  async function pickFolder() {
    const picked = await chooseFolder("一括処理するフォルダ");
    if (picked) await loadFolder(picked);
  }

  async function loadFolder(picked: string) {
    setFolder(picked);
    recordRecent(localStorage, "batch", picked);
    setFiles([]);
    setResults(null);
    setReport("");
    setProgress(null);
    setStatuses({});
    setListError("");
    setStatus({ text: "", error: false });
    setLoading(true);
    try {
      const list = await api.call<BatchListResult>("batch.run", {
        folder: picked,
        list_only: true,
      });
      setFiles(list.files);
      setStatus({ text: `対象 WAV ${list.total} 件`, error: false });
    } catch (reason) {
      const text = `フォルダを読めません: ${errorText(reason)}`;
      setListError(text);
      setStatus({ text, error: true });
    } finally {
      setLoading(false);
    }
  }

  function requestRun() {
    if (!folder || busy) return;
    if (force) {
      setConfirmForce(true);
      return;
    }
    void run(false);
  }

  async function run(overwrite: boolean) {
    setConfirmForce(false);
    setRunning(true);
    setResults(null);
    setReport("");
    setProgress(null);
    setStatuses({});
    setStatus({ text: "一括処理を開始しました…", error: false });
    try {
      const result = await api.call<BatchRunResult>("batch.run", {
        folder,
        force: overwrite,
        lyrics_mode: lyricsMode,
      });
      setResults(result.results);
      setReport(result.report);
      setFiles(result.results.map((row) => row.file));
      const done = summarizeBatch(result.results);
      setStatus({
        text:
          `完了: OK ${done.ok} / 失敗 ${done.failed} / スキップ ${done.skipped}` +
          `（全 ${result.total} 件）`,
        error: done.failed > 0,
      });
    } catch (reason) {
      setStatus({ text: `一括処理に失敗しました: ${errorText(reason)}`, error: true });
    } finally {
      setRunning(false);
      setProgress(null);
    }
  }

  return (
    <div className="batch-view">
      <div className="batch-toolbar">
        <button className="btn" onClick={() => void pickFolder()} disabled={busy}>
          フォルダを選ぶ
        </button>
        <span className="batch-folder" title={folder}>
          {folder || "フォルダ未選択"}
        </span>
        <RecentFolders role="batch" onPick={(path) => void loadFolder(path)} disabled={busy} />
        <label className="field">
          <span>歌詞</span>
          <select
            value={lyricsMode}
            onChange={(event) => setLyricsMode(event.target.value)}
            disabled={busy}
          >
            {LYRICS_MODES.map((mode) => (
              <option key={mode.value} value={mode.value}>
                {mode.label}
              </option>
            ))}
          </select>
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={force}
            onChange={(event) => setForce(event.target.checked)}
            disabled={busy}
          />
          既存の JSON を上書きする
        </label>
        <span className="top-spacer" />
        <button className="btn primary" onClick={requestRun} disabled={!folder || busy || files.length === 0}>
          実行
        </button>
      </div>

      <div className={`wave-status${status.error ? " error" : ""}`}>
        {busy ? <span className="spinner" aria-hidden="true" /> : null}
        <span className="wave-file-info">
          {files.length ? `対象 ${files.length} 件` : "フォルダを選んでください。"}
        </span>
        <span className="wave-message">
          {running && progress ? batchProgressText(progress) : status.text}
        </span>
      </div>

      <div className="batch-main">
        <section className="batch-list-wrap">
          <div className="batch-list-head">
            <span>#</span>
            <span>ファイル</span>
            <span>{results ? "結果" : "状態"}</span>
            <span>{results ? "units" : "歌詞"}</span>
            <span>note</span>
          </div>
          <div className="batch-list">
            {files.length === 0 ? (
              <div className="unit-empty">
                {listError || "フォルダを選ぶと対象の WAV を一覧します。"}
              </div>
            ) : results ? (
              results.map((row, index) => (
                <div
                  className={`batch-row ${batchRowClass(row.status)}`}
                  key={`${row.file}-${index}`}
                  title={row.note || row.file}
                >
                  <span className="batch-index">{index + 1}</span>
                  <span className="batch-file">{row.file}</span>
                  <span className="batch-status">{row.status}</span>
                  <span className="batch-units">{row.units || ""}</span>
                  <span className="batch-note">{row.note}</span>
                </div>
              ))
            ) : (
              files.map((name, index) => (
                <div className={`batch-row ${batchRowClass(statuses[name] ?? "")}`} key={name}>
                  <span className="batch-index">{index + 1}</span>
                  <span className="batch-file">{name}</span>
                  <span className="batch-status">
                    {statuses[name] ?? (progress?.file === name ? "処理中…" : "")}
                  </span>
                  <span className="batch-units" />
                  <span className="batch-note" />
                </div>
              ))
            )}
          </div>
        </section>

        <aside className="batch-side">
          <div className="side-label">進捗</div>
          <div className="batch-progress">
            <div className="batch-progress-track">
              <div
                className="batch-progress-fill"
                style={{
                  width: progress && progress.total
                    ? `${Math.round((progress.index / progress.total) * 100)}%`
                    : "0%",
                }}
              />
            </div>
            <div className="batch-progress-text">
              {progress ? batchProgressText(progress) : running ? "準備中…" : "-"}
            </div>
          </div>

          <div className="side-label">集計</div>
          <div className="batch-summary">
            {summary ? (
              <>
                <div>
                  <span>OK</span>
                  <b className="ok-text">{summary.ok}</b>
                </div>
                <div>
                  <span>失敗</span>
                  <b className={summary.failed ? "error-text" : ""}>{summary.failed}</b>
                </div>
                <div>
                  <span>スキップ</span>
                  <b>{summary.skipped}</b>
                </div>
                <div>
                  <span>units 合計</span>
                  <b>{summary.units}</b>
                </div>
              </>
            ) : (
              <div className="muted">実行後に表示します。</div>
            )}
          </div>

          <div className="side-label">レポート</div>
          <div className="batch-report" title={report}>
            {report ? basename(report) : "-"}
          </div>
          <p className="note">
            結果はフォルダ内の batch-report.tsv に保存します（batch.write_report の
            出力そのまま）。
          </p>
          {force ? (
            <p className="note error-text">
              上書き ON: 既存の .nama-voices.json を置き換えます。実行前に確認します。
            </p>
          ) : (
            <p className="note">上書き OFF: 既存の .nama-voices.json は変更しません。</p>
          )}
        </aside>
      </div>

      {confirmForce ? (
        <Modal
          title="既存の JSON を上書きします"
          onClose={() => setConfirmForce(false)}
          footer={
            <>
              <button className="btn" onClick={() => setConfirmForce(false)}>
                キャンセル
              </button>
              <button className="btn primary" onClick={() => void run(true)}>
                上書きして実行
              </button>
            </>
          }
        >
          <p className="note">
            このフォルダの .nama-voices.json は、同じ音声の素材集があっても新しく
            作り直されます。元の WAV は変更しません。
          </p>
          <p className="batch-confirm-folder">{folder}</p>
        </Modal>
      ) : null}
    </div>
  );
}

function batchRowClass(status: string): string {
  if (status === "OK") return "ok";
  if (status === "失敗") return "failed";
  if (status) return "skipped";
  return "";
}
