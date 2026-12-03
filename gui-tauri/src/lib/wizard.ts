/**
 * First-run guide. Mirrors the tkinter wizard's job (show the whole flow once,
 * reopenable later from Help) but is rewritten for the tab layout: material →
 * waveform assign & save → phoneme DB → curation. The seen flag lives in
 * localStorage beside the theme and recent folders. Pure helpers so the
 * "first run only" rule stays testable under vitest.
 */

export const WIZARD_KEY = "nama.onso.wizardSeen";

type StorageLike = {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
};

export type WizardTab = "wave" | "db" | "curate";

export type WizardStep = {
  key: string;
  title: string;
  tab: WizardTab;
  tabLabel: string;
  points: string[];
};

export const WIZARD_STEPS: WizardStep[] = [
  {
    key: "material",
    title: "素材の用意",
    tab: "wave",
    tabLabel: "波形",
    points: [
      "歌っている音源の WAV を用意します。1曲ずつで大丈夫です。",
      "元の WAV は変更しません。素材集 JSON と索引だけを書き出します。",
    ],
  },
  {
    key: "assign",
    title: "波形タブで割り当て・保存",
    tab: "wave",
    tabLabel: "波形",
    points: [
      "「WAVを開く」で音源を読み込み、歌詞を入れて音素を推定します。",
      "ずれた境界を直したら、素材集フォルダへ保存します。",
      "まとめて処理するときは、同じタブの「フォルダ一括処理」を使います。",
    ],
  },
  {
    key: "find",
    title: "音素DBで探す",
    tab: "db",
    tabLabel: "音素DB",
    points: [
      "素材集フォルダを開くと、保存したモーラを一覧で探せます。",
      "「カバレッジ」で足りないモーラを確認できます。",
    ],
  },
  {
    key: "curate",
    title: "音素の選抜で音源化",
    tab: "curate",
    tabLabel: "音素の選抜",
    points: [
      "使うモーラを選んで、音源として書き出します。",
      "書き出し先や分割などの設定は、選抜タブで指定します。",
    ],
  },
];

/** True until the guide has been closed once (or explicitly marked seen). */
export function hasSeenWizard(storage: StorageLike): boolean {
  try {
    return storage.getItem(WIZARD_KEY) === "1";
  } catch {
    // Storage disabled: behave like a first run, but never block the app.
    return false;
  }
}

export function markWizardSeen(storage: StorageLike): void {
  try {
    storage.setItem(WIZARD_KEY, "1");
  } catch {
    // A full or disabled storage only means the guide may show again.
  }
}
