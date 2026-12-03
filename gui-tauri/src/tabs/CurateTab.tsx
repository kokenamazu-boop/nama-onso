import { useEffect, useRef, useState } from "react";
import { Modal } from "../components/Modal";
import { RecentFolders } from "../components/RecentFolders";
import * as api from "../lib/api";
import {
  CURATE_DEFAULT_NAME,
  CURATE_DEFAULT_SPLIT,
  CURATE_MODES,
  curateLogStep,
  curateModeLabel,
  curateProgressLine,
  curateReportLines,
  curateStatusLine,
  curateStatusStep,
  curateSummaryLine,
  curateWriteListLine,
  needsOverwriteConfirm,
} from "../lib/curate";
import { chooseFolder, chooseOto } from "../lib/dialogs";
import { errorText, joinPath } from "../lib/format";
import { recordRecent } from "../lib/recent";
import type { CurateResult } from "../lib/types";

const DB_FOLDER_KEY = "nama.onso.dbpilot.folder";

type Status = { text: string; error: boolean };

type CurateTabProps = {
  isActive: boolean;
};

/**
 * Stage 3: the tkinter CuratorWindow moved into the single-window tab layout.
 * All judging stays in curate.py; this view only passes the same settings and
 * shows the same result lines.
 */
export default function CurateTab({ isActive }: CurateTabProps) {
  const [root, setRoot] = useState("");
  const [oto, setOto] = useState("");
  const [out, setOut] = useState("");
  const [mode, setMode] = useState<string>("two_take");
  const [splitNote, setSplitNote] = useState(CURATE_DEFAULT_SPLIT);
  const [writePrefixMap, setWritePrefixMap] = useState(true);
  const [fixOto, setFixOto] = useState(false);
  const [name, setName] = useState(CURATE_DEFAULT_NAME);
  const [author, setAuthor] = useState("");

  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [status, setStatus] = useState<Status>({
    text: "フォルダを選んで「選抜を実行」を押してください。",
    error: false,
  });
  const [result, setResult] = useState<CurateResult | null>(null);
  const [confirmForce, setConfirmForce] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const logRef = useRef<HTMLPreElement | null>(null);

  const working = running;
  const percent =
    progress && progress.total > 0
      ? Math.min(100, Math.round((progress.done / progress.total) * 100))
      : 0;

  function say(text: string, error = false) {
    setStatus({ text, error });
  }

  function addLog(lines: string | string[]) {
    const next = Array.isArray(lines) ? lines : [lines];
    setLog((current) => [...current, ...next]);
  }

  // Progress events are process-wide; keep the curate ones only.
  useEffect(() => {
    let unlisten: (() => void) | undefined;
    void api
      .onProgress((data) => {
        if (data.phase !== "curate" || typeof data.done !== "number" || !data.total) return;
        const done = data.done;
        const total = data.total;
        setProgress({ done, total });
        if (curateStatusStep(done, total)) say(curateProgressLine(done, total));
        if (curateLogStep(done)) addLog(`  ${done}/${total} ${data.name ?? ""}`.trimEnd());
      })
      .then((fn) => {
        unlisten = fn;
      });
    return () => unlisten?.();
  }, []);

  // "素材集が開かれていればそのフォルダ" — only fill an empty field so typed paths win.
  useEffect(() => {
    if (!isActive) return;
    const saved = localStorage.getItem(DB_FOLDER_KEY);
    if (!saved) return;
    setRoot((current) => current.trim() || saved);
  }, [isActive]);

  useEffect(() => {
    const node = logRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [log]);

  async function pickRoot() {
    const picked = await chooseFolder("WAVが入ったフォルダ");
    if (picked) {
      setRoot(picked);
      recordRecent(localStorage, "curate.root", picked);
    }
  }

  async function pickOto() {
    const picked = await chooseOto();
    if (picked) setOto(picked);
  }

  async function pickOut() {
    const picked = await chooseFolder("選抜結果の出力フォルダ");
    if (picked) {
      setOut(picked);
      recordRecent(localStorage, "curate.out", picked);
    }
  }

  function requestRun() {
    if (working) return;
    if (!root.trim()) {
      say("元のWAVフォルダを選んでください。", true);
      return;
    }
    if (!out.trim()) {
      say("出力先フォルダを選んでください。", true);
      return;
    }
    void run(false);
  }

  function preparedLog(): string[] {
    return [`元: ${root.trim()}`, `出力: ${out.trim()}  モード: ${mode}  分割: ${splitNote.trim() || CURATE_DEFAULT_SPLIT}`];
  }

  async function run(force: boolean) {
    setConfirmForce(false);
    setFailure(null);
    setResult(null);
    setRunning(true);
    setProgress(null);
    setLog(preparedLog());
    say("解析中…");
    if (root.trim()) recordRecent(localStorage, "curate.root", root.trim());
    if (out.trim()) recordRecent(localStorage, "curate.out", out.trim());
    try {
      const info = await api.call<CurateResult>("curate.run", {
        root: root.trim(),
        out: out.trim(),
        oto: oto.trim(),
        fix: fixOto,
        force,
        mode,
        split_note: splitNote.trim() || CURATE_DEFAULT_SPLIT,
        write_prefix_map: writePrefixMap,
        name: name.trim() || CURATE_DEFAULT_NAME,
        author: author.trim(),
      });
      setResult(info);
      const summary = info.manifest.summary;
      say(curateStatusLine(summary));
      addLog([
        "",
        curateSummaryLine(summary),
        ...curateReportLines(info.rerecords),
        "",
        curateWriteListLine(),
      ]);
    } catch (reason) {
      const text = errorText(reason);
      if (!force && needsOverwriteConfirm(text)) {
        say("出力先にファイルがあります。作り直すか確認してください。", true);
        setConfirmForce(true);
        return;
      }
      say("失敗しました。", true);
      addLog("失敗: " + text);
      setFailure(text);
    } finally {
      setRunning(false);
      setProgress(null);
    }
  }

  async function openFolder() {
    if (!result) return;
    try {
      await api.openPath(result.out);
    } catch (reason) {
      say(`開けません: ${errorText(reason)}`, true);
    }
  }

  async function openSelectionCsv() {
    if (!result) return;
    try {
      await api.openPath(joinPath(result.out, "selection.csv"));
    } catch (reason) {
      say(`開けません: ${errorText(reason)}`, true);
    }
  }

  const statusText = running && progress ? curateProgressLine(progress.done, progress.total) : status.text;

  return (
    <div className="tab-pane curate-tab">
      <div className="curate-scroll">
        <p className="curate-intro">
          録音したテイク（1ファイル1音節）から、使うWAVを選びます。元WAVは変更しません。
        </p>

        <section className="curate-card">
          <div className="form-row">
            <span className="form-label">元のWAV</span>
            <div className="folder-field">
              <input
                value={root}
                onChange={(event) => setRoot(event.target.value)}
                spellCheck={false}
                placeholder="WAVが入ったフォルダ"
                disabled={working}
              />
              <RecentFolders
                role="curate.root"
                onPick={(path) => setRoot(path)}
                disabled={working}
              />
              <button className="btn" onClick={() => void pickRoot()} disabled={working}>
                参照
              </button>
            </div>
          </div>
          <div className="form-row">
            <span className="form-label">oto.ini</span>
            <div className="folder-field">
              <input
                value={oto}
                onChange={(event) => setOto(event.target.value)}
                spellCheck={false}
                placeholder="既存のoto.ini（任意。未指定なら元フォルダ内を探します）"
                disabled={working}
              />
              <button className="btn" onClick={() => void pickOto()} disabled={working}>
                参照
              </button>
            </div>
          </div>
          <div className="form-row">
            <span className="form-label">出力先</span>
            <div className="folder-field">
              <input
                value={out}
                onChange={(event) => setOut(event.target.value)}
                spellCheck={false}
                placeholder="選抜結果の出力フォルダ"
                disabled={working}
              />
              <RecentFolders
                role="curate.out"
                onPick={(path) => setOut(path)}
                disabled={working}
              />
              <button className="btn" onClick={() => void pickOut()} disabled={working}>
                参照
              </button>
            </div>
          </div>

          <div className="curate-settings">
            <div className="curate-setting-line">
              <label className="field">
                <span>モード</span>
                <select
                  value={mode}
                  onChange={(event) => setMode(event.target.value)}
                  disabled={working}
                >
                  {CURATE_MODES.map((item) => (
                    <option key={item.value} value={item.value}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>分割点</span>
                <input
                  className="curate-split"
                  value={splitNote}
                  onChange={(event) => setSplitNote(event.target.value)}
                  spellCheck={false}
                  disabled={working}
                />
              </label>
              <span className="curate-hint">（_L は下／_H は上）</span>
            </div>
            <div className="curate-setting-line">
              <label className="check">
                <input
                  type="checkbox"
                  checked={writePrefixMap}
                  onChange={(event) => setWritePrefixMap(event.target.checked)}
                  disabled={working}
                />
                prefix.map も出力（classic UTAU用）
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  checked={fixOto}
                  onChange={(event) => setFixOto(event.target.checked)}
                  disabled={working}
                />
                OTOを補正する（既存oto.iniの値を注文書3.7のルールで直す）
              </label>
            </div>
            <div className="curate-setting-line">
              <label className="field">
                <span>音源名</span>
                <input
                  className="curate-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  disabled={working}
                />
              </label>
              <label className="field">
                <span>作者</span>
                <input
                  className="curate-author"
                  value={author}
                  onChange={(event) => setAuthor(event.target.value)}
                  disabled={working}
                />
              </label>
            </div>
          </div>

          <div className="curate-actions">
            <button className="btn primary" onClick={requestRun} disabled={working}>
              選抜を実行
            </button>
            <button className="btn" onClick={() => void openFolder()} disabled={!result || working}>
              出力フォルダを開く
            </button>
            <button
              className="btn"
              onClick={() => void openSelectionCsv()}
              disabled={!result || working}
            >
              selection.csv を開く
            </button>
            <div className="curate-progress">
              <div className="batch-progress-track">
                <div className="batch-progress-fill" style={{ width: `${percent}%` }} />
              </div>
              <span className={`status${status.error ? " error" : ""}`}>
                {running ? <span className="spinner" aria-hidden="true" /> : null}
                {statusText}
              </span>
            </div>
          </div>
          <p className="curate-mode-note muted">
            モード: {curateModeLabel(mode)}
          </p>
        </section>

        {result ? (
          <section className="curate-card">
            <div className="curate-card-head">
              <h2>再録候補</h2>
              <span className="muted">{result.rerecords.length} 件</span>
            </div>
            {result.rerecords.length ? (
              <div className="curate-table">
                <div className="curate-table-head">
                  <span>優先度</span>
                  <span>エイリアス</span>
                  <span>種類</span>
                  <span>理由</span>
                  <span>目標</span>
                </div>
                <div className="curate-table-body">
                  {result.rerecords.map((row) => (
                    <div className="curate-table-row" key={`${row.priority}-${row.alias}`}>
                      <span className={`curate-priority ${row.priority.toLowerCase()}`}>
                        {row.priority}
                      </span>
                      <span>{row.alias}</span>
                      <span className="muted">{row.kind}</span>
                      <span title={row.reason}>{row.reason}</span>
                      <span className="muted" title={row.target}>
                        {row.target}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p className="note">再録候補はありません。</p>
            )}
          </section>
        ) : null}

        <section className="curate-card curate-log-card">
          <div className="curate-card-head">
            <h2>ログ</h2>
          </div>
          <pre className="curate-log" ref={logRef}>
            {log.length ? log.join("\n") : "ここに進捗と結果を表示します。"}
          </pre>
        </section>
      </div>

      {confirmForce ? (
        <Modal
          title="出力先にファイルがあります"
          onClose={() => setConfirmForce(false)}
          footer={
            <>
              <button className="btn" onClick={() => setConfirmForce(false)}>
                キャンセル
              </button>
              <button className="btn primary" onClick={() => void run(true)}>
                作り直す
              </button>
            </>
          }
        >
          <p className="note">
            このツールが作った wav/ とCSV・oto.ini などを消して作り直します。
            （他のファイルは残します）よろしいですか？
          </p>
          <p className="batch-confirm-folder">{out}</p>
        </Modal>
      ) : null}

      {failure ? (
        <Modal
          title="選抜に失敗"
          onClose={() => setFailure(null)}
          footer={
            <button className="btn primary" onClick={() => setFailure(null)}>
              閉じる
            </button>
          }
        >
          <p className="form-error">{failure}</p>
          <p className="note">設定やフォルダを直して、もう一度「選抜を実行」を押してください。</p>
        </Modal>
      ) : null}
    </div>
  );
}
