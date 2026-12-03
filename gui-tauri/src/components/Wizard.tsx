import { useState } from "react";
import { Modal } from "./Modal";
import { WIZARD_STEPS } from "../lib/wizard";

type WizardProps = {
  onClose: () => void;
};

/**
 * The first-run guide: one short step per tab, with the step rail on the left
 * so the whole flow stays visible. Closing at any point is enough — there is
 * nothing to install or confirm here.
 */
export function Wizard({ onClose }: WizardProps) {
  const [index, setIndex] = useState(0);
  const step = WIZARD_STEPS[index];
  const last = index === WIZARD_STEPS.length - 1;

  return (
    <Modal
      title="はじめての案内"
      wide
      onClose={onClose}
      footer={
        <>
          <span className="wizard-foot-note">
            この画面はヘッダーの「ヘルプ」からいつでも開けます。
          </span>
          {index > 0 ? (
            <button className="btn" onClick={() => setIndex(index - 1)}>
              戻る
            </button>
          ) : null}
          {last ? (
            <button className="btn primary" onClick={onClose}>
              はじめる
            </button>
          ) : (
            <button className="btn primary" onClick={() => setIndex(index + 1)}>
              次へ
            </button>
          )}
          <button className="btn" onClick={onClose}>
            閉じる
          </button>
        </>
      }
    >
      <p className="wizard-intro">なま音素で素材集を作る流れを、順番に案内します。</p>
      <ol className="wizard-steps">
        {WIZARD_STEPS.map((item, itemIndex) => (
          <li key={item.key}>
            <button
              className={`wizard-step${itemIndex === index ? " active" : ""}`}
              onClick={() => setIndex(itemIndex)}
              aria-current={itemIndex === index ? "step" : undefined}
            >
              <span className="wizard-step-number">{itemIndex + 1}</span>
              <span className="wizard-step-title">{item.title}</span>
              <span className="wizard-step-tab">{item.tabLabel}</span>
            </button>
          </li>
        ))}
      </ol>
      <section className="wizard-detail" aria-live="polite">
        <h3>
          {index + 1}. {step.title}
          <span className="wizard-tab-pill">{step.tabLabel}タブ</span>
        </h3>
        <ul>
          {step.points.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ul>
      </section>
    </Modal>
  );
}
