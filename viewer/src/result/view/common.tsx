// Shared pieces of the results UI (result/view): following a ResultModel, numbers and colours of
// lines, a popover and the limit of a filter. Styles in result.css (classes r-*, under .ui).

import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import type { ResultModel } from "../model";
import { COLORS } from "../../style";
import type { Line } from "../../types";
import { t } from "../../i18n";
import { clearanceText, isTight, tightKey } from "../../tight";
import { ICONS } from "../../ui/icons";
import "./result.css";
import "../../profile.css";

/** Draw the component again after every change of the model. */
export function useModel(model: ResultModel) {
  const [, setTick] = useState(0);
  useEffect(() => model.subscribe(() => setTick((n) => n + 1)), [model]);
}

/** A number with `digits` decimals, "–" when it is not known. */
export function num(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined || !isFinite(v) ? "–" : v.toFixed(digits);
}

/** The colour of a line on the map (style.ts; another run's colour for its lines). */
export function lineColor(l: Line): string {
  return l.run ? l.run.color : l.over ? COLORS.over : COLORS.clean;
}

/** A small bar in a line's colour (CSSOM, which the CSP allows). */
export function Swatch({color, class: cls}: {color: string; class?: string}) {
  return <i class={"r-sw" + (cls ? " " + cls : "")} style={{background: color}} aria-hidden="true" />;
}

/** A count with a no-break space as the thousands separator: 2 010 351. */
export function count(n: number): string {
  return Math.round(n).toLocaleString("en").replace(/,/g, " ");
}

/** The ring with "!" of a tight line (tight.ts), before its clearance; its title says what it means. */
export function TightMark({lift}: {lift?: number | null}) {
  return <i class="r-tight" role="img" aria-label={t("ui.tight.label")} title={tightKey(lift)} />;
}

/** A line's clearance in a row: the tight mark and the clearance rounded down for a tight line. */
export function Clearance({line: l, lift}: {line: Line; lift?: number | null}) {
  return <span class="r-clr">{isTight(l.clr) && <TightMark lift={lift} />}{clearanceText(l.clr)} m</span>;
}

/** The kit's "alert" icon, drawn for the tight mark (decorative: its holder carries the name). */
function AlertIcon() {
  return <svg class="u-ic" viewBox="0 0 24 24" aria-hidden="true" dangerouslySetInnerHTML={{__html: ICONS.alert}} />;
}

/** The result view's tight mark: the kit's "alert" icon in the tight ink (--tight-ink), its name "Tight", its title
 *  (a mouse's tooltip) the key's words (an attribute: a row's text stays its values). */
export function TightIcon({lift}: {lift?: number | null}) {
  return <span class="vl-tight" role="img" aria-label={t("ui.tight.label")} title={tightKey(lift)}><AlertIcon /></span>;
}

/** The key line of the tight mark, under a list that holds a tight line; `drawn`: with the result view's mark
 *  (TightIcon). */
export function TightKey({lift, drawn}: {lift?: number | null; drawn?: boolean}) {
  return <p class={drawn ? "u-small r-tight-key vl-key" : "u-small r-tight-key"}>
    {drawn ? <span class="vl-tight" aria-hidden="true"><AlertIcon /></span> : <i class="r-tight" aria-hidden="true" />}{tightKey(lift)}</p>;
}

/** The first cells of a line's row (the list, the choice of spots on the map): its colour, length, height
 *  (the mean height, or the highest point with `height` "hmax") and clearance (with the tight mark; `lift`:
 *  the run's A-frame height for the mark's words). */
export function LineCells({line: l, height = "hmean", lift}: {line: Line; height?: "hmean" | "hmax"; lift?: number | null}) {
  const h = height === "hmax" ? l.hmax : l.hmean;
  return <>
    <Swatch color={lineColor(l)} />
    <span>{num(l.len)} m</span>
    <span>{Number.isFinite(h) ? num(h, height === "hmax" ? 0 : 1) + " m" : "–"}</span>
    <Clearance line={l} lift={lift} />
  </>;
}

const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ");
export { cx };

const FOCUSABLE = "button:not([disabled]), [href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex='-1'])";

/** A button that opens a panel under it; Esc, a click outside or the focus leaving closes it, from the panel's first
 *  draw. The focus goes to the panel's first control when it opens (unless a key or a press has moved it into the
 *  panel since, or the box has closed itself since), and back to the button when it closes while the focus was in it
 *  (Esc, a choice that closes it). */
export function Popover({button, label, align = "left", children, open: openProp, onOpen}:
                        {button: (open: boolean, toggle: () => void) => ComponentChildren; label: string;
                         align?: "left" | "right"; children: ComponentChildren | (() => ComponentChildren);
                         open?: boolean; onOpen?: (open: boolean) => void}) {
  const [own, setOwn] = useState(false);
  const open = openProp ?? own;
  // closed by the box itself (Esc, a press outside, the focus leaving, its button) since the panel was drawn open
  const closed = useRef(false);
  const set = (v: boolean) => { if (!v) closed.current = true; setOwn(v); onOpen?.(v); };
  const ref = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const trigger = () => ref.current?.querySelector<HTMLElement>(FOCUSABLE);  // the button comes before the panel
  // where the focus was as the panel was drawn open (after the refs: a field that focuses itself as it is drawn)
  const opened = useRef<Element | null>(null);
  // Esc and a press outside are heard from the panel's first draw: a layout effect runs before the paint, an effect
  // only after the next frame (or 35 ms), and an Esc or a press in that frame went unheard
  useLayoutEffect(() => {
    if (!open) return;
    opened.current = document.activeElement;
    closed.current = false;
    const outside = (e: Event) => { if (ref.current && !ref.current.contains(e.target as Node)) set(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); set(false); trigger()?.focus(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  useEffect(() => {
    if (!open) return;
    // Its first control, or the panel itself while its content loads (Compare's list of runs); not when the focus has
    // moved into the panel since it was drawn: this runs only after the next frame (or 35 ms), and a key pressed
    // meanwhile (Tab to a row's box, then Space) has moved it there, which this must not take back; nor when the box
    // closed itself meanwhile (the closing render runs this first, while the panel going away is still there)
    const at = document.activeElement, moved = !!at && at !== opened.current && !!panel.current?.contains(at);
    if (!moved && !closed.current) (panel.current?.querySelector<HTMLElement>(FOCUSABLE) ?? panel.current)?.focus();
    return () => {
      // Closed with the focus inside (now gone with the panel): back to the button
      const at = document.activeElement;
      if (!at || at === document.body || (panel.current && panel.current.contains(at))) {
        setTimeout(() => { if (document.activeElement === document.body) trigger()?.focus(); });
      }
    };
  }, [open]);
  const left = (e: FocusEvent) => {
    const to = e.relatedTarget as Node | null;
    if (open && to && ref.current && !ref.current.contains(to)) set(false);
  };
  return <div class="r-popwrap" ref={ref} onFocusOut={left}>
    {button(open, () => set(!open))}
    {open && <div ref={panel} class={cx("u-panel r-pop", align === "right" && "r-pop-right")} role="dialog" aria-label={label}
                  tabIndex={-1}>
      {typeof children === "function" ? children() : children}</div>}
  </div>;
}

let limits = 0;  // ids of the limits' sliders

export interface Bounds { min: number; max: number }

/** A filter's limit: a slider over the lines' range and a number field; at the end of the range, no
 *  limit. The groups are computed when the slider is released. */
export function Limit({label, value, range, step, kind, unit, onChange}: {
  label: string; value: number | null; range: Bounds; step: number; kind: "min" | "max"; unit: string;
  onChange(v: number | null): void;
}) {
  const [draft, setDraft] = useState<number | null>(null);
  const low = Math.floor(range.min / step) * step, high = Math.ceil(range.max / step) * step;
  const end = kind === "min" ? low : high;
  const shown = draft ?? value ?? end;
  const commit = (v: number) => {
    setDraft(null);
    onChange(!isFinite(v) || (kind === "min" ? v <= low : v >= high) ? null : v);
  };
  const digits = step < 1 ? 1 : 0;
  const fill = `${high > low ? Math.max(0, Math.min(100, (shown - low) / (high - low) * 100)) : 0}%`;
  const style = {"--u-fill": fill};
  const id = useRef("r-lim-" + (++limits)).current;
  return <div class={cx("r-limit", value !== null && "r-set")}>
    <div class="r-limit-head">
      <label for={id}>{label}</label>
      <span class="r-limit-val">
        <input type="number" class="u-input r-num" key={String(shown)} step={step} aria-label={label}
               placeholder={end.toFixed(digits)}
               defaultValue={value === null && draft === null ? "" : shown.toFixed(digits)}
               onChange={(e) => e.currentTarget.value.trim() === "" ? onChange(null) : commit(+e.currentTarget.value)} />
        <span class="u-small">{unit}</span>
      </span>
    </div>
    <input type="range" id={id} class="u-range" min={low} max={high} step={step} value={shown} style={style}
           onInput={(e) => setDraft(+e.currentTarget.value)} onChange={(e) => commit(+e.currentTarget.value)} />
  </div>;
}
