import { useEffect, useRef, useState } from "react";
import * as api from "../lib/api";
import {
  ALCHEMY_DEFAULT_CROSSFADE_MS,
  ALCHEMY_MAX_CROSSFADE_MS,
  ALCHEMY_MIN_CROSSFADE_MS,
  ALCHEMY_NO_INDEX_MESSAGE,
  DB_FOLDER_KEY,
  candidateCells,
  candidateKey,
  candidateRef,
  clampCrossfade,
  defaultSelection,
  emptySideMessage,
  joinSummary,
  type AlchemyCandidate,
  type AlchemyCandidatesResult,
  type AlchemyPreviewResult,
  type AlchemySaveResult,
} from "../lib/alchemy";
import { errorText } from "../lib/format";
import type { BuildResult } from "../lib/types";

type Status = { text: string; error: boolean };
type Notice = { text: string; error: boolean };
type Side = "cons" | "vowel";

type AlchemyTabProps = {
  isActive: boolean;
};

type CandidateListProps = {
  title: string;
  side: Side;
  list: AlchemyCandidate[];
  selectedKey: string | null;
  playing: string | null;
  emptyText: string;
  onSelect: (key: string) => void;
  onPreview: (candidate: AlchemyCandidate, side: Side) => void;
};

function CandidateList({
  title,
  side,
  list,
  selectedKey,
  playing,
  emptyText,
  onSelect,
  onPreview,
}: CandidateListProps) {
  return (
    <section className="alchemy-side">
      <div className="alchemy-side-head">
        <h2>{title}</h2>
        <span className="muted">{list.length} 件</span>
      </div>
      <div className="alchemy-row alchemy-row-head" aria-hidden="true">
        <span>発音</span>
        <span>音程</span>
        <span>明るさ</span>
        <span>長さms</span>
        <span>★</span>
        <span />
      </div>
      <div className="alchemy-list" role="listbox" aria-label={title}>
        {list.length === 0 ? (
          <div className="alchemy-empty">{emptyText}</div>
        ) : (
          list.map((candidate) => {
            const key = candidateKey(candidate);
            const cells = candidateCells(candidate);
            const selected = key === selectedKey;
            const playKind = `${side}:${key}`;
            return (
              <div
                key={key}
                role="option"
                aria-selected={selected}
                className={`alchemy-row${selected ? " selected" : ""}${
                  playing === playKind ? " playing" : ""
                }`}
                title={`${cells.label}  ${cells.pitch}  明るさ ${cells.bright}  ${cells.length}ms`}
                onClick={() => onSelect(key)}
              >
                <span className="alchemy-name">{cells.label}</span>
                <span>{cells.pitch}</span>
                <span>{cells.bright}</span>
                <span>{cells.length}</span>
                <span className="star">{cells.star}</span>
                <button
                  type="button"
                  className="btn small alchemy-play"
                  aria-label={`${cells.label} を試聴`}
                  title="試聴"
                  onClick={(event) => {
                    event.stopPropagation();
                    onPreview(candidate, side);
                  }}
                >
                  {playing === playKind ? "■" : "▶"}
                </button>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}

/**
 * Phoneme alchemy tab: enter one kana mora, pick one consonant-side and one
 * vowel-side candidate, audition the joined result and save it.
 *
 * The material folder is the one the DB tab has open (the sidecar keeps that
 * index open). All synthesis/candidate logic stays in sidecar/alchemy.py.
 */
export default function AlchemyTab({ isActive }: AlchemyTabProps) {
  const [folder, setFolder] = useState("");
  const [kana, setKana] = useState("");
  const [result, setResult] = useState<AlchemyCandidatesResult | null>(null);
  const [consKey, setConsKey] = useState<string | null>(null);
  const [vowelKey, setVowelKey] = useState<string | null>(null);
  const [crossfade, setCrossfade] = useState(ALCHEMY_DEFAULT_CROSSFADE_MS);
  const [busy, setBusy] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>({
    text: "かなを入力して「候補を探す」を押してください。",
    error: false,
  });
  const [notice, setNotice] = useState<Notice | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const [previewInfo, setPreviewInfo] = useState<AlchemyPreviewResult | null>(null);
  const [saved, setSaved] = useState<AlchemySaveResult | null>(null);

  const audioContext = useRef<AudioContext | null>(null);
  const audioSource = useRef<AudioBufferSourceNode | null>(null);
  const playToken = useRef(0);

  const working = busy !== null;

  const consList = result?.cons_candidates ?? [];
  const vowelList = result?.vowel_candidates ?? [];
  const consSelected = consList.find((candidate) => candidateKey(candidate) === consKey) ?? null;
  const vowelSelected =
    vowelList.find((candidate) => candidateKey(candidate) === vowelKey) ?? null;
  const canCombine = !!result && !!consSelected && !!vowelSelected && !working;

  function storedFolder(): string {
    try {
      return (localStorage.getItem(DB_FOLDER_KEY) ?? "").trim();
    } catch {
      return "";
    }
  }

  function say(text: string, error = false) {
    setStatus({ text, error });
  }

  function stopAudio() {
    playToken.current += 1;
    const source = audioSource.current;
    audioSource.current = null;
    if (source) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        // already stopped
      }
    }
    setPlaying(null);
  }

  /** One preview at a time: stop the previous sound before decoding the next. */
  async function playClip(
    kind: string,
    fetchClip: () => Promise<{ path: string; info?: AlchemyPreviewResult }>,
  ) {
    stopAudio();
    const token = playToken.current;
    try {
      const clip = await fetchClip();
      if (token !== playToken.current) return;
      if (clip.info) setPreviewInfo(clip.info);
      const bytes = await api.readFileBytes(clip.path);
      if (token !== playToken.current) return;
      const context = audioContext.current ?? new AudioContext();
      audioContext.current = context;
      if (context.state === "suspended") await context.resume();
      const buffer = await context.decodeAudioData(bytes);
      if (token !== playToken.current) return;
      const source = context.createBufferSource();
      source.buffer = buffer;
      source.connect(context.destination);
      source.onended = () => {
        if (audioSource.current === source) {
          audioSource.current = null;
          setPlaying(null);
        }
      };
      audioSource.current = source;
      setPlaying(kind);
      source.start();
    } catch (reason) {
      if (token === playToken.current) {
        setPlaying(null);
        setNotice({ text: `試聴に失敗: ${errorText(reason)}`, error: true });
      }
    }
  }

  useEffect(() => {
    if (!isActive) return;
    setFolder(storedFolder());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive]);

  useEffect(
    () => () => {
      const source = audioSource.current;
      if (source) {
        source.onended = null;
        try {
          source.stop();
        } catch {
          // already stopped
        }
      }
      void audioContext.current?.close();
    },
    [],
  );

  async function findCandidates() {
    if (working) return;
    const dir = storedFolder();
    setFolder(dir);
    if (!dir) {
      setResult(null);
      setConsKey(null);
      setVowelKey(null);
      setPreviewInfo(null);
      setSaved(null);
      setNotice({ text: ALCHEMY_NO_INDEX_MESSAGE, error: true });
      say("音素DBで素材フォルダを開いてください。", true);
      return;
    }
    const text = kana.trim();
    if (!text) {
      setNotice({ text: "作りたい音（かな1モーラ）を入力してください。", error: true });
      say("かなを入力してください。", true);
      return;
    }
    stopAudio();
    setBusy("候補を探しています…");
    setNotice(null);
    setPreviewInfo(null);
    setSaved(null);
    try {
      const data = await api.call<AlchemyCandidatesResult>("alchemy.candidates", {
        kana: text,
      });
      setResult(data);
      const pick = defaultSelection(data);
      setConsKey(pick.consKey);
      setVowelKey(pick.vowelKey);
      const reason = emptySideMessage(data);
      if (reason) setNotice({ text: reason, error: true });
      say(`子音側 ${data.cons_candidates.length} 件 / 母音側 ${data.vowel_candidates.length} 件`);
    } catch (reason) {
      setResult(null);
      setConsKey(null);
      setVowelKey(null);
      const text = errorText(reason);
      setNotice({ text: `候補を取得できません: ${text}`, error: true });
      say("候補を取得できませんでした。", true);
    } finally {
      setBusy(null);
    }
  }

  async function playCandidate(candidate: AlchemyCandidate, side: Side) {
    const kind = `${side}:${candidateKey(candidate)}`;
    if (playing === kind) {
      stopAudio();
      return;
    }
    setNotice(null);
    await playClip(kind, async () => {
      const clip = await api.call<{ path: string }>("db.preview", {
        bank_path: candidate.bank_path,
        unit_id: candidate.unit_id,
      });
      return { path: clip.path };
    });
  }

  async function playMix() {
    if (!result || !consSelected || !vowelSelected || working) return;
    if (playing === "mix") {
      stopAudio();
      return;
    }
    setBusy("合成しています…");
    setNotice(null);
    try {
      const body = {
        kana: result.kana,
        cons: candidateRef(consSelected),
        vowel: candidateRef(vowelSelected),
        crossfade_ms: clampCrossfade(crossfade),
      };
      await playClip("mix", async () => {
        const clip = await api.call<AlchemyPreviewResult>("alchemy.preview", body);
        return { path: clip.path, info: clip };
      });
    } finally {
      setBusy(null);
    }
  }

  async function saveMix() {
    if (!result || !consSelected || !vowelSelected || working) return;
    stopAudio();
    setBusy("保存しています…");
    setNotice(null);
    setSaved(null);
    try {
      const info = await api.call<AlchemySaveResult>("alchemy.save", {
        kana: result.kana,
        cons: candidateRef(consSelected),
        vowel: candidateRef(vowelSelected),
        crossfade_ms: clampCrossfade(crossfade),
      });
      setSaved(info);
      setPreviewInfo(info);
      say(`保存しました: ${info.name}(曲名「${info.song}」/ タグ「${info.tags}」)`);
    } catch (reason) {
      const text = errorText(reason);
      setNotice({ text: `保存できません: ${text}`, error: true });
      say("保存に失敗しました。", true);
    } finally {
      setBusy(null);
    }
  }

  async function rebuildIndex() {
    if (working) return;
    const dir = (saved?.folder || storedFolder() || folder).trim();
    if (!dir) {
      setNotice({ text: "索引を更新する素材フォルダが分かりません。", error: true });
      return;
    }
    setBusy("索引を更新しています…");
    setNotice(null);
    try {
      const info = await api.call<BuildResult>("db.build", { folders: [dir] });
      setFolder(info.folder);
      say(
        `索引を更新しました（素材集 ${info.banks_total} / 候補 ${info.units_total}）`,
      );
    } catch (reason) {
      const text = errorText(reason);
      setNotice({ text: `索引を更新できません: ${text}`, error: true });
      say("索引の更新に失敗しました。", true);
    } finally {
      setBusy(null);
    }
  }

  const consEmptyText = result
    ? result.cons_empty
      ? result.message || `子音「${result.cons}」の候補が素材にありません。`
      : "候補がありません。"
    : "かなを入力して「候補を探す」を押してください。";
  const vowelEmptyText = result
    ? vowelList.length
      ? ""
      : `母音「${result.vowel}」の候補が素材にありません。`
    : "かなを入力して「候補を探す」を押してください。";
  const statusText = busy ?? status.text;

  return (
    <div className="tab-pane alchemy-tab">
      <header className="alchemy-top">
        <span className="folder-label">素材フォルダ（音素DBで開いているもの）</span>
        <span className="alchemy-folder" title={folder}>
          {folder || "（音素DBでまだ開いていません）"}
        </span>
      </header>

      <section className="alchemy-query">
        <label className="field">
          <span>作りたい音（かな1モーラ）</span>
          <input
            className="alchemy-kana"
            value={kana}
            onChange={(event) => setKana(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                void findCandidates();
              }
            }}
            placeholder="か"
            spellCheck={false}
            disabled={working}
          />
        </label>
        <button
          type="button"
          className="btn primary"
          onClick={() => void findCandidates()}
          disabled={working}
        >
          候補を探す
        </button>
        {result ? (
          <span className="alchemy-parsed">
            子音 {result.cons || "-"} ＋ 母音 {result.vowel || "-"}（{result.kana}）
          </span>
        ) : null}
        <span className={`status${status.error ? " error" : ""}`}>
          {working ? <span className="spinner" aria-hidden="true" /> : null}
          {statusText}
        </span>
      </section>

      {notice ? (
        <div
          className={`alchemy-notice${notice.error ? " error" : ""}`}
          role="status"
        >
          {notice.text}
        </div>
      ) : null}

      <div className="alchemy-main">
        <CandidateList
          title="子音側"
          side="cons"
          list={consList}
          selectedKey={consKey}
          playing={playing}
          emptyText={consEmptyText}
          onSelect={setConsKey}
          onPreview={(candidate, side) => void playCandidate(candidate, side)}
        />
        <CandidateList
          title="母音側"
          side="vowel"
          list={vowelList}
          selectedKey={vowelKey}
          playing={playing}
          emptyText={vowelEmptyText}
          onSelect={setVowelKey}
          onPreview={(candidate, side) => void playCandidate(candidate, side)}
        />
      </div>

      {previewInfo || saved ? (
        <div className="alchemy-results">
          {previewInfo ? (
            <div className="alchemy-result-line">
              合成: {previewInfo.duration.toFixed(3)} 秒 ・ {joinSummary(previewInfo.join)}
              {previewInfo.join.mode === "alchemy"
                ? ` ・ ${previewInfo.consonant.display || previewInfo.consonant.name} ＋ ${
                    previewInfo.vowel_candidate.display || previewInfo.vowel_candidate.name
                  }`
                : ""}
            </div>
          ) : null}
          {saved ? (
            <div className="alchemy-result-line ok-text">
              保存: WAV <span className="alchemy-result-path">{saved.wav_path}</span> ／ 素材集{" "}
              <span className="alchemy-result-path">{saved.bank_path}</span>
              （「索引を更新」で音素DBに反映）
            </div>
          ) : null}
        </div>
      ) : null}

      <footer className="alchemy-actions">
        <label className="alchemy-crossfade">
          <span>クロスフェード</span>
          <input
            type="range"
            min={ALCHEMY_MIN_CROSSFADE_MS}
            max={ALCHEMY_MAX_CROSSFADE_MS}
            step={1}
            value={crossfade}
            onChange={(event) => setCrossfade(Number(event.target.value))}
            disabled={working}
          />
          <span className="alchemy-crossfade-value">{clampCrossfade(crossfade)}ms</span>
        </label>
        <button
          type="button"
          className="btn"
          onClick={() => void playMix()}
          disabled={!canCombine && playing !== "mix"}
        >
          {playing === "mix" ? "■ 停止" : "▶ 合成を試聴"}
        </button>
        <button
          type="button"
          className="btn primary"
          onClick={() => void saveMix()}
          disabled={!canCombine}
        >
          保存
        </button>
        <button
          type="button"
          className="btn"
          onClick={() => void rebuildIndex()}
          disabled={working || !(saved?.folder || folder)}
          title="保存した音を音素DBの検索に反映する"
        >
          索引を更新
        </button>
        <span className="alchemy-selection">
          {consSelected ? `子音: ${candidateCells(consSelected).label}` : "子音: 未選択"} ／{" "}
          {vowelSelected ? `母音: ${candidateCells(vowelSelected).label}` : "母音: 未選択"}
        </span>
      </footer>
    </div>
  );
}
