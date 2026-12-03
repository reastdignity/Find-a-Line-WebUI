// The search panel: the switch "Basic · Advanced" (docs/line-volume/spec-search.md 1.2). Basic (BasicPane.tsx):
// the goals, Where, "Reaching the anchors" (the access mark, on in Basic), the rig in use. Advanced: Where, the run's name, the goals as cards with "Custom", the key
// fields and "More settings" by topic, a dot on every value that differs from Basic's ("reset" puts Basic's back)
// and, in "Clearance model", the rigging saved as a rig. Where (Point · Area · Along cliffs · File) is one block
// shown in either tab. The bar with the size word, the receipt and the start is a bar of its own (EstimateBar),
// which the page places under the panel (NewSearch's bottom bar). UsageMeters shows the user's quotas;
// SearchIntro, "How a search works", opens from its link. Styles in search.css (s-*), under the kit's .ui root.

import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import { api, type Estimate, type Field as SchemaField, type Usage, type UsageItem } from "../app/api";
import { boxOf, parseValue, withValue } from "../app/request";
import { errorText, label, parts as textParts, t } from "../i18n";
import { Button, Field, Hint, Progress, Range, RangePair, Segmented, TOUCH, useMedia, type Option } from "../ui/components";
import { Icon } from "../ui/icons";
import { IntroLink, useIntro } from "../ui/Intro";
import { useAccessHelp } from "../access";
import { accessSkipped, BASIC_ACCESS, differing, receiptParts, receiptShort, rigOf, rigProblem, sameRig, sizeOf, withBasicValue } from "./basic";
import { BasicBottom, BasicTop, GoalCards, ReturnDialog, RigWindow, type RigAsk } from "./BasicPane";
import { areaDetail, NameBox } from "./NameBox";
import { PlaceBox } from "./PlaceBox";
import { SearchIntro } from "./SearchIntro";
import { fmt, KEY_FIELDS, withinLimits, type PickerField, type ReturnAsk, type SearchMode, type SearchState } from "./useSearch";
import "./search.css";

const cx = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(" ");

/** The modes of Where; on a phone "Along cliffs" is "Cliffs". */
const modes = (phone?: boolean): Option<SearchMode>[] => [
  {value: "point", label: t("ui.search.mode_point"), icon: "pin"}, {value: "area", label: t("ui.search.mode_area"), icon: "poly"},
  {value: "cliffs", label: t(phone ? "ui.search.mode_cliffs_short" : "intro.search.mode_cliffs"), icon: "cliff"},
  {value: "file", label: t("ui.search.mode_file"), icon: "file"},
];

let ids = 0;
const useId = (prefix: string) => useState(() => `${prefix}-${++ids}`)[0];

const unitOf = (name: string) => t(`field.${name}.unit`);

/** A value with its unit as the hints write it ("30°", "5 %", "200 m"). */
const withUnit = (value: number, unit: string) => unit === "°" ? `${value}°` : unit ? `${value} ${unit}` : String(value);

/** The site's bounds in words (hint.bounds.*), "" without any; `factor`: at least this many times
 *  the grid size (--group-distance). */
function boundsText(low: number | null | undefined, high: number | null | undefined, unit: string,
                    factor?: number | null): string {
  if (factor) return t("hint.bounds.factor", {factor});
  const min = low ?? null, max = high ?? null;
  if (min !== null && max !== null) return t("hint.bounds.both", {min: withUnit(min, unit), max: withUnit(max, unit)});
  if (min !== null) return t("hint.bounds.min", {min: withUnit(min, unit)});
  if (max !== null) return t("hint.bounds.max", {max: withUnit(max, unit)});
  return "";
}

/** The "?" text of a field: its hint from the catalogue (or `key`'s) and the site's bounds. */
const hintOf = (field: SchemaField, key = `field.${field.name}.help`) =>
  [t(key), boundsText(field.min, field.max, unitOf(field.name), field.min_factor)].filter(Boolean).join(" ");

// ---- where -----------------------------------------------------------------------------------

function BufferField({s}: {s: SearchState}) {
  const field = s.byName.buffer;
  const id = useId("s-buffer");
  if (!field) return null;
  const max = Math.max(field.max ?? 1000, s.buffer);
  return <Field label={label("buffer")} value={`${s.buffer} m`} htmlFor={id} hint={hintOf(field)}>
    <Range id={id} label={label("buffer")} value={s.buffer} min={10} max={max} step={10} onInput={s.setBuffer} />
  </Field>;
}

/** Enter in Limit to commits a valid box at once (P6 a); any other text is looked up, as the mock-up does. */
const isBox = (text: string) => boxOf(text) !== null;

/** An area picker of Where ("Named OSM area", "Limit to"): NameBox listing only areas (/api/place's "areas"), its
 *  text committed when the field is left (useSearch), the kind first in a row's second line (P1 c), no icon (P2 a). */
function AreaPicker({s, field, id, phone, children}:
                    {s: SearchState; field: PickerField; id: string; phone?: boolean; children?: ComponentChildren}) {
  return <NameBox id={id} text={field === "osm" ? s.osmText : s.withinText} setText={(text) => s.setText(field, text)}
                  lookup={(q) => api.places(q, true).then((r) => r.places)} onPick={(m) => s.pick(field, m)}
                  onCommit={() => s.commit(field)} commitsOnEnter={field === "within" ? isBox : undefined}
                  placeholder={t("ui.search.osm_placeholder")} placeholderTouch={t("ui.search.osm_placeholder_touch")}
                  listLabel={t("ui.search.area_list")} nothingText={t("ui.search.no_area")} detail={areaDetail}
                  phone={phone} onList={(state) => s.setList(field, state)} class={field === "within" ? "s-within" : ""}>
    {children}</NameBox>;
}

/** Where a search goes: one block, shown in Basic and in Advanced. */
function Where({s, phone}: {s: SearchState; phone?: boolean}) {
  const radiusField = s.byName.radius;
  const id = useId("s-where");
  const touch = useMedia(TOUCH);  // a tap, not a click, on a touch screen
  // what clear() empties (a picker's text too while it is typed)
  const placed = !!(s.point || s.shapes > 0 || s.file || s.osmText || s.withinText || s.name);
  const where = useRef<HTMLDivElement>(null);
  // The button goes with what it cleared, so the focus moves within the block, never to the page: where the pointer
  // is fine to its first control (the place box); on a touch screen to the chosen "Where" mode however the button was
  // pressed (a tap, a key, a screen reader's activation, which Chromium sends as a click of detail 0 like a key), as a
  // focused text field would open the on-screen keyboard
  const clear = () => {
    s.clear();
    where.current?.querySelector<HTMLElement>(touch ? "[role=radio][aria-checked=true]" : "input, button")?.focus();
  };
  const withinHelp = touch ? "field.within.help_touch" : "field.within.help";  // Limit to's "?" (T9, T10)
  const areas = s.shapes > 0 && <p class="s-hint s-areas">
    {t("ui.search.areas", {count: s.areas})}
    {s.shapes !== s.areas && ` ${t("ui.search.shapes", {count: s.shapes})}`}</p>;
  return <div class="s-where" ref={where}>
    {s.mode !== "file" && <PlaceBox place={s.place} phone={phone} onMoved={s.placeMoved} />}
    <Segmented label={t("basic.where")} options={modes(phone)} value={s.mode} onChange={s.setMode} />
    {s.mode === "point" && <>
      <p class="s-hint s-point">{s.point ? <><Icon name="pin" />{textParts("ui.search.centre", {lat: s.point[0].toFixed(5), lon: s.point[1].toFixed(5)})}
        {"; "}{touch ? t("ui.search.point_move_touch") : t("ui.search.point_move")}</>
        : touch ? t("ui.search.point_hint_touch") : t("ui.search.point_hint")}</p>
      {radiusField && <Field label={label("radius")} value={`${s.radius} m`} htmlFor={id} hint={hintOf(radiusField)}>
        <Range id={id} label={label("radius")} value={s.radius} min={50} step={50}
               max={Math.max(radiusField.max ?? 5000, s.radius)} onInput={s.setRadius} />
      </Field>}
    </>}
    {s.mode === "area" && <>
      <Segmented label={t("ui.search.mode_area")} value={s.areaKind} onChange={s.setAreaKind}
                 options={[{value: "draw", label: t("ui.search.area_draw")}, {value: "osm", label: t("ui.search.area_osm")}]} />
      {s.areaKind === "draw" ? <>
        <p class="s-hint">{t("ui.search.draw_hint")}</p>
        {areas}
        <BufferField s={s} />
      </> : <Field label={t("hint.area_name.label")} htmlFor={id}
                   hint={t(touch ? "hint.area_name.help_touch" : "hint.area_name.help")}>
        <AreaPicker s={s} field="osm" id={id} phone={phone} />
      </Field>}
    </>}
    {s.mode === "cliffs" && <>
      <Segmented label={t("ui.search.along")} value={s.coastKind} onChange={s.setCoastKind}
                 options={[{value: "cliffs", label: t("ui.search.cliffs")}, {value: "coast", label: t("intro.search.coast")}]} />
      <Field label={label("within")} htmlFor={id}
             hint={s.byName.within ? hintOf(s.byName.within, withinHelp) : t(withinHelp)}>
        <AreaPicker s={s} field="within" id={id} phone={phone}>
          <Button onClick={s.takeMapView}>{t("ui.search.map_view")}</Button>
        </AreaPicker>
      </Field>
      <BufferField s={s} />
    </>}
    {s.mode === "file" && <>
      <Field label={t("hint.area_file.label")} htmlFor={id} hint={t("hint.area_file.help")}
             help={s.file && t("ui.search.file_shapes", {file: s.file.name, n: s.file.areas.features.length})}>
        <input id={id} key={s.fileKey} class="s-file" type="file" accept=".geojson,.json,.kml,.gpx"
               onChange={(e) => s.readFile(e.currentTarget)} />
      </Field>
      {areas}
      <BufferField s={s} />
    </>}
    {placed && <div class="s-row-end">
      <Button kind="ghost" icon="close" onClick={clear}>{t("ui.search.clear")}</Button>
    </div>}
  </div>;
}

// ---- Advanced: the goal cards, the key fields, the dots ---------------------------------------

/** A field's label with Advanced's dot when its value differs from Basic's. */
const Dotted = ({on, children}: {on: boolean; children: string}) => <span class={cx(on && "s-changed")}>{children}</span>;

/** "reset": Basic's value back, the focus to the field. */
function ResetButton({s, names, focusId}: {s: SearchState; names: string[]; focusId?: string}) {
  if (!names.some((n) => s.differs(n))) return null;
  return <button type="button" class="u-link s-reset" title={t("basic.reset_title")}
                 onClick={() => {
                   s.setValues(names.reduce((v, n) => withBasicValue(v, n, s.base, s.defaults), s.values));
                   // the button goes with the change: the focus to the field
                   if (focusId) setTimeout(() => document.getElementById(focusId)?.focus());
                 }}>{t("basic.reset")}</button>;
}

function KeyFields({s}: {s: SearchState}) {
  const {byName} = s;
  const low = Number(s.value("min_length")), high = Number(s.value("max_length"));
  const diff = Number(s.value("max_anchor_diff_m"));
  const lengthMax = Math.max(byName.max_length?.max ?? 1000, high);
  const diffMax = Math.max(100, diff);
  const source = byName.source;
  const sourceId = useId("s-source");
  return <div class="s-keys">
    {byName.min_length && byName.max_length && <div data-field="min_length"><Field
      label={<Dotted on={s.differs("min_length") || s.differs("max_length")}>{t("hint.length.label")}</Dotted>}
      hintLabel={t("hint.length.label")}
      hint={[t("hint.length.help"), boundsText(byName.min_length.min, byName.max_length.max, "m")].filter(Boolean).join(" ")}
      value={<>{`${low} – ${high} m`} <ResetButton s={s} names={["min_length", "max_length"]} /></>}
      help={s.problems.min_length && <span class="s-problem">{s.problems.min_length}</span>}>
      <RangePair label={t("hint.length.label")} low={low} high={high} min={5} max={lengthMax} step={5}
                 onInput={(a, b) => s.setValues(withLengths(s, a, b))} />
    </Field></div>}
    {byName.max_anchor_diff_m && <div data-field="max_anchor_diff_m"><Field
      label={<Dotted on={s.differs("max_anchor_diff_m")}>{label("max_anchor_diff_m")}</Dotted>}
      hintLabel={label("max_anchor_diff_m")} hint={hintOf(byName.max_anchor_diff_m)}
      value={<>{t("basic.diff_value", {diff})} <ResetButton s={s} names={["max_anchor_diff_m"]} /></>}>
      <Range label={label("max_anchor_diff_m")} value={diff} min={0} max={diffMax} step={1}
             onInput={(v) => s.setValue("max_anchor_diff_m", v)} />
    </Field></div>}
    {source && <div data-field="source"><Field label={<Dotted on={s.differs("source")}>{label("source")}</Dotted>} htmlFor={sourceId}
                      hintLabel={label("source")} hint={hintOf(source)}
                      value={<ResetButton s={s} names={["source"]} focusId={sourceId} />}
                      help={<a class="s-help-link" href="/coverage" target="_blank" rel="noopener">{t("ui.coverage.where")}</a>}>
      <select id={sourceId} class="u-input" value={String(s.value("source"))}
              onChange={(e) => s.setValue("source", e.currentTarget.value)}>
        {source.choices!.map((c) => <option value={c}>{source.choice_labels?.[c] ?? c}</option>)}
      </select>
    </Field></div>}
  </div>;
}

/** The changed values with a new length range (a value equal to the default is not kept). */
function withLengths(s: SearchState, low: number, high: number): Record<string, unknown> {
  return withValue(withValue(s.values, s.byName.min_length, low), s.byName.max_length, high);
}

// ---- more settings ---------------------------------------------------------------------------

function ParamInput({field, value, onChange, id, invalid}:
                    {field: SchemaField; value: unknown; onChange(v: unknown): void; id: string; invalid: boolean}) {
  const shown = value === undefined ? field.default : value;
  if (field.type === "boolean") {
    return <input id={id} type="checkbox" class="u-check s-check" checked={!!shown} onChange={(e) => onChange(e.currentTarget.checked)} />;
  }
  if (field.type === "choice") {
    return <select id={id} class="u-input" value={shown === null || shown === undefined ? "" : String(shown)}
                   onChange={(e) => onChange(e.currentTarget.value === "" ? null : e.currentTarget.value)}>
      {field.optional && <option value="">{t("ui.search.default_option")}</option>}
      {field.choices!.map((c) => <option value={c}>{field.choice_labels?.[c] ?? c}</option>)}
    </select>;
  }
  const text = shown === null || shown === undefined ? "" : String(shown);
  const changed = (e: Event) => onChange(parseValue(field, (e.currentTarget as HTMLInputElement).value));
  // A number field keeps what is being typed (defaultValue, read when it is left: the page is drawn
  // again on every event of the queue); a new value from elsewhere (reset) gives it a new key
  const unit = unitOf(field.name);
  const unitId = unit ? `${id}-unit` : undefined;
  const input = field.type === "number" || field.type === "integer"
    ? <input id={id} key={`${field.name}:${text}`} class={cx("u-input", invalid && "s-invalid")} type="number"
             step={field.type === "integer" ? 1 : "any"} defaultValue={text} min={field.min ?? undefined}
             max={field.max ?? undefined} placeholder={field.optional ? t("ui.search.default_placeholder") : ""} onChange={changed}
             aria-invalid={invalid || undefined} aria-describedby={unitId} />
    : <input id={id} class="u-input" type="text" value={text} placeholder={field.optional ? t("ui.search.default_placeholder") : ""}
             onInput={changed}
             aria-describedby={unitId} />;
  if (!unit) return input;
  // The unit at the right end of the box (not in the label); the text stays clear of it (--s-unit: its width)
  return <span class="s-unit-box" style={{"--s-unit": `${[...unit].length}ch`}}>
    {input}<span class="s-unit" id={unitId}>{unit}</span>
  </span>;
}

function Setting({s, field}: {s: SearchState; field: SchemaField}) {
  const id = useId("s-f");
  const changed = s.differs(field.name);
  const problem = s.problems[field.name];
  // The access mark's "?" opens the help it shares with Basic's row and the result page (the key of the three
  // states), in place under the field, not the bubble of the field's own hint
  const access = field.name === BASIC_ACCESS;
  const help = useAccessHelp(t("hint.about", {label: label(field.name)}));
  return <div class={cx("s-setting", changed && "s-is-changed")} data-field={field.name}>
    <Field htmlFor={id} label={<Dotted on={changed}>{label(field.name)}</Dotted>}
           hintLabel={label(field.name)} hint={access ? undefined : hintOf(field)}
           hintButton={access ? help.button : undefined}
           value={<ResetButton s={s} names={[field.name]} focusId={id} />}
           help={problem && <span class="s-problem">{problem}</span>}>
      <ParamInput id={id} field={field} value={s.values[field.name]} invalid={!!problem}
                  onChange={(v) => s.setValue(field.name, v)} />
    </Field>
    {access && help.panel}
  </div>;
}

/** "Clearance model" ends with the rigging shown saved as a rig: into the rig in use (at once), or as a new rig
 *  (the rig's window, filled). */
function SaveRig({s, onRig}: {s: SearchState; onRig(ask: RigAsk): void}) {
  const r = s.rigs;
  const shown = rigOf(s.resolved);
  const same = r.inUse ? sameRig(shown, r.inUse.values) : false;
  const full = r.rigs.length >= r.max;
  const [message, setMessage] = useState("");
  const key = JSON.stringify(shown);
  useEffect(() => setMessage(""), [key]);  // a new value: the last save's words go (not when the rig in use changes)
  const into = async () => {
    const problem = rigProblem(shown, s.byName);
    if (problem) { setMessage(problem); return; }
    const target = r.inUse!;
    try {
      await r.change(target.id, {values: shown});
      setMessage(t("basic.saved_into", {name: target.name}));
    } catch (e) {
      setMessage((e as Error).message);  // a coded answer: its text from the catalogue (ApiError, i18n.detailMessage)
    }
  };
  // The rig in use gone (deleted on another device: "rig_missing" reloads the list, or found so when the page
  // loaded): another rig stands in for Basic, but "Save into" stays off until the user chooses a rig in Basic, so a
  // save never moves to a rig the user did not pick
  const lost = r.lost;
  const asNew = () => {
    const problem = rigProblem(shown, s.byName);
    if (problem) { setMessage(problem); return; }
    onRig({mode: r.inUse ? "new" : "first", values: shown, from: "advanced"});
  };
  const note = message || (lost ? t("error.rig_missing")
    : full && !same && r.inUse ? t("basic.full_save_into", {max: r.max, name: r.inUse.name})
    : r.inUse && same ? t("basic.same_values", {name: r.inUse.name}) : t("basic.rig_keeps"));
  return <div class="s-rig-save">
    <div class="s-rig-ask">
      {r.inUse && <Button disabled={same || lost} onClick={into}>{t("basic.save_into", {name: r.inUse.name})}</Button>}
      <Button disabled={full} onClick={asNew}>{t(r.inUse ? "basic.save_new" : "basic.save_mine")}</Button>
    </div>
    <p class="u-small" aria-live="polite">{note}</p>
  </div>;
}

/** A topic of More settings: open at first when it is "lines" or has values that differ from Basic's, then as the
 *  user leaves it (a reset does not fold it under the pointer); opened when a field of it is asked for. */
function Topic({s, topic, title, fields, onRig}:
               {s: SearchState; topic: string; title: string; fields: SchemaField[]; onRig(ask: RigAsk): void}) {
  const count = fields.filter((f) => s.differs(f.name)).length;
  const asked = () => !!s.focus && fields.some((f) => f.name === s.focus!.field);
  const [open, setOpen] = useState(() => topic === "lines" || count > 0 || asked());
  useLayoutEffect(() => { if (asked()) setOpen(true); }, [s.focus?.n]);  // before AdvancedPane focuses the field
  return <details class="s-topic" open={open} data-topic={topic}
                  onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
    <summary><Icon name="next" class="s-topic-mark" /><span class="u-grow">{title}</span>
      {count > 0 && <span class="u-badge">{count}</span>}</summary>
    <div class="s-topic-body">
      {fields.map((f) => <Setting key={f.name} s={s} field={f} />)}
      {topic === "rigging" && <SaveRig s={s} onRig={onRig} />}
    </div>
  </details>;
}

function MoreSettings({s, onRig}: {s: SearchState; onRig(ask: RigAsk): void}) {
  const topics = Object.entries(s.schema.topics).filter(([t]) => t !== "where");
  const fields = s.schema.fields.filter((f) => f.topic && f.topic !== "where" && !KEY_FIELDS.includes(f.name));
  const changed = fields.filter((f) => s.differs(f.name)).length;
  const asked = () => !!s.focus && (s.focus.field === "more" || fields.some((f) => f.name === s.focus!.field));
  const [open, setOpen] = useState(asked);
  useLayoutEffect(() => { if (asked()) setOpen(true); }, [s.focus?.n]);
  return <div class="s-more" data-field="more">
    <button type="button" class="u-item s-more-head" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Icon name="filter" /><span class="u-grow">{t("ui.search.more")}</span>
      {changed > 0 && <span class="u-badge">{t("basic.changed", {count: changed})}</span>}
      <span class="u-badge">{fields.length}</span><Icon name={open ? "down" : "next"} />
    </button>
    {open && <div class="s-topics">
      {topics.map(([topic, title]) => {
        const these = fields.filter((f) => f.topic === topic);
        if (!these.length) return null;
        return <Topic key={topic} s={s} topic={topic} title={title} fields={these} onRig={onRig} />;
      })}
    </div>}
  </div>;
}

/** The Advanced tab above Where: "Filled from Basic: <goal>, <rig>." (only when its values came from Basic, not from
 *  a request opened in Advanced) and how many values differ from Basic's. */
function AdvancedTop({s}: {s: SearchState}) {
  const dots = differing(s.resolved, s.base).length;
  const goal = s.goalOf(s.goal);
  const rig = s.rigs.inUse ? s.rigs.inUse.name : t("basic.from_starting");
  return <p class="s-from">{s.filled && <>{t("basic.from", {goal: goal?.label ?? s.goal, rig})}{" "}</>}
    {dots ? t("basic.differ", {count: dots}) : t("basic.differ_none")}</p>;
}

/** The Advanced tab under Where: the run's name, the goal cards, the key fields, More settings. */
function AdvancedBottom({s, onRig}: {s: SearchState; onRig(ask: RigAsk): void}) {
  const nameField = s.byName.name;
  const nameId = useId("s-name");
  // A field asked for (the receipt, "Lighter"): MoreSettings and its Topic open it (their layout effects), then it
  // is focused once it is drawn (a few frames at most)
  useEffect(() => {
    if (!s.focus) return;
    const field = s.focus.field;
    let timer: ReturnType<typeof setTimeout> | undefined, tries = 10;
    const focus = () => {
      const box = field === "name" ? document.getElementById(nameId)?.parentElement
        : document.querySelector(`.s-pane [data-field="${field}"]`);
      const target = field === "more" ? box?.querySelector<HTMLElement>(".s-more-head")
        : box?.querySelector<HTMLElement>("input, select, button.s-more-head");
      if (target && target.getClientRects().length) {
        box?.scrollIntoView?.({block: "center"});
        target.focus();
      } else if (tries-- > 0) timer = setTimeout(focus, 50);
    };
    timer = setTimeout(focus);
    return () => clearTimeout(timer);
  }, [s.focus?.n]);
  return <>
    {nameField && <Field label={label("name")} htmlFor={nameId} hint={hintOf(nameField)}>
      <input id={nameId} class="u-input" type="text" value={s.name} placeholder={t("ui.search.name_placeholder")}
             onInput={(e) => s.setName(e.currentTarget.value)} />
    </Field>}
    <h2 class="u-h s-gap">{t("topic.lines")}</h2>
    <Field label={t("hint.presets.label")} hint={t("hint.presets.help")}><GoalCards s={s} /></Field>
    <KeyFields s={s} />
    <MoreSettings s={s} onRig={onRig} />
  </>;
}

// ---- the bar: the size word, the receipt and the start -----------------------------------------

/** The size word with its "?": the causes, the measured factors (part M3: kept lines, a leash fall space of 6 m,
 *  the square rule), the example, "a rough guide". */
function SizeWord({s, phone, keep}: {s: SearchState; phone?: boolean; keep?: number}) {
  const size = sizeOf(s.resolved, s.km2);
  const why = size.causes.length ? t("basic.size.why", {word: size.word, causes: size.causes.join(", ")})
    : t("basic.size.why_none", {word: size.word});
  return <div class="s-size" style={keep ? {minWidth: `${keep}px`} : undefined}>
    <span class={`sz sz-${size.level}`} data-size={size.level}>{size.word}</span>
    <Hint label={t("basic.size.label")}>
      <span class="s-tip-p">{why}</span>
      <span class="s-tip-p">{t("basic.size.factors")}</span>
      <span class="s-tip-p">{t("basic.size.example")}</span>
      <span class="s-tip-p">{t("basic.size.rough")}</span>
    </Hint>
    {!phone && size.causes.length > 0 && <span class="s-size-why">{size.causes.join(", ")}</span>}
  </div>;
}

/** The line of the bar while an area picker holds a text not yet left (the user's T5, T12, T14 and their touch twins,
 *  map-start): what to do with the list open, after "No area by that name", or else; or what is missing once the field
 *  was emptied (the request's own messages). "" otherwise. */
function heldLine(s: SearchState, touch: boolean): string {
  const twin = (key: string) => t(touch ? `${key}_touch` : key);
  if (s.held === "typed") {
    return s.list === "open" ? twin("ui.search.name_listed") : s.list === "none" ? twin("ui.search.name_none")
      : twin("ui.search.name_typed");
  }
  if (s.held === "emptied") return t(s.mode === "area" ? "error.need_osm_name" : "error.within_missing");
  return "";
}

/** How many warnings the bar writes out before its link "Show N more warnings": a desktop two (the user, 2026-12-02
 *  and 2026-12-03); the compact bar of a phone, unfolded, one (the user, 2026-12-03: "A phone writes the first warning
 *  and "Show 3 more warnings"; the desktop keeps two"). */
const WARNINGS_SHOWN = 2;
const WARNINGS_SHOWN_COMPACT = 1;

/** Whether a box that scrolls (`of()`: none, or one that does not scroll, is neither) has more under its lower edge
 *  (`below`: search.css draws its fade then) and whether it scrolls at all; measured after every render, at its
 *  scroll and when the box or a child of it changes size (a turn, a font, the list opened). */
function useOverflow(of: () => HTMLElement | null): {below: boolean; scrolls: boolean} {
  const [state, setState] = useState({below: false, scrolls: false});
  const read = useRef(of);
  read.current = of;
  const measure = useRef(() => {
    const box = read.current();
    const over = box ? box.scrollHeight - box.clientHeight : 0;
    // (a scroll position is fractional at a phone's pixel ratio: 1 px of slack)
    const next = {scrolls: over > 1, below: !!box && over - box.scrollTop > 1};
    setState((was) => was.below === next.below && was.scrolls === next.scrolls ? was : next);
  }).current;
  useLayoutEffect(measure);
  const watched = useRef<{box: HTMLElement; watch: ResizeObserver} | null>(null);
  useEffect(() => {
    const box = of();
    if (watched.current?.box !== box) {
      if (watched.current) {
        watched.current.box.removeEventListener("scroll", measure);
        watched.current.watch.disconnect();
      }
      watched.current = box ? {box, watch: new ResizeObserver(measure)} : null;
      if (box) {
        box.addEventListener("scroll", measure, {passive: true});
        watched.current?.watch.observe(box);
      }
    }
    if (box) for (const child of box.children) watched.current?.watch.observe(child);  // (one already watched: nothing)
  });
  useEffect(() => () => {
    watched.current?.box.removeEventListener("scroll", measure);
    watched.current?.watch.disconnect();
  }, []);
  return state;
}

/** A warning of an estimate: what it is (its code; the text itself of one without a code) and its sentence in the
 *  page's words (a coded one by its code's text). */
interface Warning { code: string; text: string }

/** The warnings among an estimate's messages: those of kind "warning". */
const warningsOf = (messages: Estimate["messages"]): Warning[] => messages.filter(([kind]) => kind === "warning")
  .map(([, text, info]) => ({code: info?.code ?? text, text: info ? errorText(info, text) : text}));

/** The bottom bar (both tabs): the estimate's warnings written out, the size word, km², the data source and grid of
 *  the estimate, what it downloads and (without limits, over the command line's bound) the working disk, the receipt
 *  (each part opens its field in Advanced; a Where problem or a refusal replaces it), the estimate's state when it is
 *  not simply ready, "Start search". The first WARNINGS_SHOWN warnings are written out and a link opens the rest: on
 *  a desktop above everything else in the bar. On a phone (`phone`) the compact bar: one line "<goal or Custom> ·
 *  <lengths> · <rig>" that unfolds the receipt, the source and the grid; with warnings a row of their count above it
 *  unfolds the bar too, where the list stands first with WARNINGS_SHOWN_COMPACT sentences (folding the bar folds the
 *  list); a box that scrolls fades at its lower edge while more lies under it. A screen reader hears every sentence
 *  once, from a region that stands before they come (the visible list is none: a phone's is not displayed while
 *  folded). While the next estimate is asked for, the last one's warnings stay drawn and the facts keep their room
 *  (nothing in the bar, nor the map under it, moves at every change of the request); the warnings go with an answer that
 *  has none, a refusal, a pause, no answer or an incomplete request. While an area picker holds
 *  a text not yet left the request counts as incomplete (heldLine in place of the receipt, no estimate shown: P4 a,
 *  P5 a). */
export function EstimateBar({search: s, usage, phone}: {search: SearchState; usage?: Usage | null; phone?: boolean}) {
  const touch = useMedia(TOUCH);
  const held = heldLine(s, touch);
  const status = held ? "incomplete" : s.estimate.status;
  const estimate = held ? null : s.estimate.estimate;
  const message = held || s.estimate.message;
  const [open, setOpen] = useState(false);
  // the set of warnings the list was opened for (their codes, in order: a number that changes inside a
  // sentence is the same warning): any other set, or none, folds it for good
  const [opened, setOpened] = useState("");
  const summary = useRef<HTMLButtonElement>(null);
  // the messages of the last estimate, kept while the next one is waited for
  const kept = useRef<Estimate["messages"]>([]);
  const countId = useId("s-count"), sumId = useId("s-sum");
  const limit = withinLimits(usage ?? null, estimate, s.km2);
  const state = status === "ready" ? (limit && !limit.ok ? "warn" : "ok")
    : status === "refused" ? "bad" : status === "paused" || status === "unavailable" ? "warn" : "idle";
  // A Where problem (the request is a message) or a refusal of the estimate replaces the receipt
  const problem = status === "incomplete" || status === "refused" ? message : "";
  const estimating = status === "waiting" || status === "loading";
  const line = problem ? ""
    : status === "paused" ? t("ui.search.paused", {message}) + (s.estimate.retrying ? ` ${t("ui.search.retrying")}` : "")
    : status === "unavailable" ? t("ui.search.no_estimate", {message})
    : limit ? limit.text : "";
  // The warnings drawn (and said: the polite copy) are the last estimate's until the next answer: the same warnings
  // coming again are the same nodes (said once, the list and a phone's box as they were); gone once there is no
  // estimate to wait for
  if (estimate || !estimating) kept.current = estimate ? estimate.messages : [];
  const warnings = warningsOf(kept.current);
  const key = warnings.map((w) => w.code).join("\n");
  const more = key !== "" && opened === key;
  useEffect(() => { if (opened && opened !== key) setOpened(""); }, [key]);
  const goal = s.tab === "basic" ? s.goalOf(s.goal)?.label ?? null
    : s.preset && s.preset !== "custom" ? s.goalOf(s.preset)?.label ?? null : null;
  // an estimate that says the area is too wide for the access grid: the receipt's part says the mark is left out
  // (while its warning is drawn: with the kept messages)
  const parts = receiptParts(s.resolved, s.defaults, s.rigs.inUse, s.name, accessSkipped(kept.current));
  const unfolded = open && !problem;
  // the daily limit's "within" text folds away on a phone; a refusal or an error always shows
  const quiet = state === "ok";
  // the working disk: a fact only in the local app and only over the command line's bound; the estimate says so
  // (jobs.quick_estimate `disk_shown`: the bound and the site are Python's)
  const disk = !!estimate && !!estimate.disk_shown;
  // folding a phone's bar folds its list of warnings too
  const fold = () => { setOpen(false); setOpened(""); };
  const heard = warnings.map((w, i) => <span key={`${i} ${w.code}`} class="s-said">{w.text} </span>);
  const atRest = phone ? WARNINGS_SHOWN_COMPACT : WARNINGS_SHOWN;
  const linked = warnings.length > atRest;
  // A phone with warnings: everything that unfolds but the button (the sentences, the receipt, the facts and, while
  // the bar is unfolded, its line) scrolls together in one box, so the rows the bar keeps under it are known and
  // "Start search" stays on the screen (search.css .s-unfolded); folded, a line that must show stands where it did
  const together = !!phone && warnings.length > 0;
  const lineInside = together && unfolded;
  const bar = useRef<HTMLDivElement>(null), box = useRef<HTMLDivElement>(null);
  const receiptBox = useRef<HTMLParagraphElement>(null), link = useRef<HTMLButtonElement>(null);
  // what lies under the lower edge of the box that scrolls (the box; without warnings the summary of a phone's
  // unfolded bar, which scrolls by itself): its fade (search.css .s-below) and whether it scrolls at all
  const inBox = useOverflow(() => together && unfolded ? box.current : null);
  const inReceipt = useOverflow(() => phone && !together && unfolded ? receiptBox.current : null);
  // The box's own Tab stop (what scrolls must be reachable: axe-core's scrollable-region-focusable) only while it
  // scrolls and holds no control (one warning: no link); once it has the focus it keeps the stop until left
  const stop = together && !linked && (inBox.scrolls || (!!box.current && box.current === document.activeElement));
  // While the next estimate is waited for, the facts keep the room they had when the last one was ready (the
  // planner's decision, fix round 3): each fact a box of its measured size, empty but the first, where
  // "Estimating…" stands (no stale fact is shown), the area an empty box where only the estimate knew it (an area
  // search), the size word at least its width and the daily limit's line (it needs an estimate) an empty line of its
  // height; so neither the bar nor anything in it moves, "Start search" too. Measured at every render while
  // ready (a fact not displayed, as in a folded phone's bar, keeps no room); forgotten on any other state (refused,
  // unavailable, paused, incomplete): the next wait shows "Estimating…" alone
  const room = useRef<{facts: {w: number; h: number}[]; line: {h: number; cls: string} | null;
                       area: {w: number; h: number} | null; size: number} | null>(null);
  if (!estimating && status !== "ready") room.current = null;
  useLayoutEffect(() => {
    if (status !== "ready" || !bar.current) return;
    const size = (e: Element) => { const r = e.getBoundingClientRect(); return {w: r.width, h: r.height}; };
    const shown = [...bar.current.querySelectorAll(".s-stat-source")].filter((e) => e.getClientRects().length);
    const line = bar.current.querySelector(".s-bar-line"), area = bar.current.querySelector(".s-stat-area");
    const word = bar.current.querySelector(".s-size");
    room.current = {facts: shown.map(size),
                    line: line && line.getClientRects().length ? {h: size(line).h, cls: line.className} : null,
                    area: area && area.getClientRects().length ? size(area) : null, size: word ? size(word).w : 0};
  });
  const spare = estimating ? room.current : null;
  // While the bar of a phone is unfolded, the form's column above it is hidden whenever less than its first row
  // (the tabs) would show (the user's answer of 2026-12-03, "Hide a strip too thin for the tabs"): search.css hides
  // it by the class `s-hides-form` (nothing of it drawn, none of its controls focused or pressed); a taller strip
  // stays as it is, cut by the bar's edge. Measured at every render, when the bar changes size and at a resize
  const [hidesForm, setHidesForm] = useState(false);
  const measureStrip = () => {
    const b = bar.current;
    const column = phone && unfolded && b ? b.closest(".c-newsearch, .s-kit")?.querySelector<HTMLElement>(".c-form, .s-c-form") : null;
    const tabs = column?.querySelector<HTMLElement>(".s-tabs");
    let thin = false;
    if (b && column && tabs) {
      const top = column.getBoundingClientRect().top;
      const firstRow = tabs.getBoundingClientRect().bottom - top + column.scrollTop;  // as laid out, not as scrolled
      thin = b.getBoundingClientRect().top - top < firstRow - 0.5;
    }
    setHidesForm((was) => was === thin ? was : thin);
  };
  useLayoutEffect(measureStrip);
  const strip = useRef(measureStrip);
  strip.current = measureStrip;
  useEffect(() => {
    const watch = new ResizeObserver(() => strip.current());
    if (bar.current) watch.observe(bar.current);
    const resized = () => strip.current();
    window.addEventListener("resize", resized);
    return () => { watch.disconnect(); window.removeEventListener("resize", resized); };
  }, []);
  // a press of the link in a phone's box: the link ("Show fewer" or "Show N more warnings" now) is kept in sight,
  // clear of the fade, by scrolling the box alone
  const reveal = useRef(false);
  useLayoutEffect(() => {
    if (!reveal.current) return;
    reveal.current = false;
    const b = box.current, l = link.current;
    if (!b || !l || !together) return;
    const edge = b.getBoundingClientRect(), at = l.getBoundingClientRect();
    const fade = parseFloat(getComputedStyle(b, "::after").height) || 0;
    if (at.top < edge.top) b.scrollTop -= edge.top - at.top;
    else if (at.bottom > edge.bottom - fade) b.scrollTop += at.bottom - (edge.bottom - fade);
  });
  const list = warnings.length > 0 && <ul class="s-warnings">
    {(more ? warnings : warnings.slice(0, atRest)).map((w, i) =>
      <li key={`${i} ${w.code}`} class="s-warning"><Icon name="warn" /><span>{w.text}</span></li>)}
    {linked && <li class="s-warn-fold">
      <button type="button" class="u-link s-warn-more" aria-expanded={more} ref={link} onClick={() => {
        reveal.current = true;
        setOpened(more ? "" : key);
      }}>
        {more ? t("ui.search.warnings_fewer") : t("ui.search.warnings_more", {count: warnings.length - atRest})}
      </button></li>}
  </ul>;
  const receipt = <p class={cx("s-receipt", !together && inReceipt.below && "s-below")} ref={receiptBox}
                     aria-live={phone ? undefined : "polite"}>
    {problem ? <span class="s-problem">{problem}</span> : parts.map((p, i) =>
      <span key={p.field + i} class={cx(p.wide && "s-wide-only")}>{i > 0 && " · "}
        {/* a phone: plain words (one button into Advanced stands under them); a desktop: each part opens its setting */}
        {phone ? <span data-field={p.field}>{p.text}</span>
          : <button type="button" data-field={p.field} title={t("basic.receipt.open")}
                    onClick={() => s.toAdvanced(p.field)}>{p.text}{p.tail && <span class="s-wide-only">{p.tail}</span>}</button>}</span>)}
  </p>;
  // the estimate's facts after the area: the source and its grid, the tiles, what it downloads (from 1 MB on:
  // "about", or "at least" where the estimate knows a lower bound) and the working disk
  const facts = <>
    {estimate && <div class="s-stat s-stat-source"><b>{estimate.source}</b>
      <span>{textParts("ui.search.stat_grid", {res: estimate.resolution})}</span></div>}
    {estimating && (spare && spare.facts.length ? spare.facts.map((r, i) =>
      <div key={`room ${i}`} class={cx("s-stat s-stat-source s-room", i === 0 && "s-estimating")} style={{width: `${r.w}px`, height: `${r.h}px`}}>
        {i === 0 && <span>{t("ui.search.estimating")}</span>}</div>)
      : <div class="s-stat s-stat-source s-estimating"><span>{t("ui.search.estimating")}</span></div>)}
    {estimate && estimate.tiles > 1 && <div class="s-stat s-stat-source"><b>{estimate.tiles}</b>
      <span>{t("ui.search.stat_tiles")}</span></div>}
    {estimate && estimate.download_mb >= 1 && <div class="s-stat s-stat-source s-stat-download">
      <b>{t(estimate.at_least ? "ui.search.stat_download_at_least" : "ui.search.stat_download_about", {mb: estimate.download_mb})}</b>
      <span>{t("ui.search.stat_download")}</span></div>}
    {estimate && disk && <div class="s-stat s-stat-source s-stat-disk">
      <b>{t("ui.search.stat_disk_gb", {gb: fmt(estimate.work_gb)})}</b><span>{t("ui.search.stat_disk")}</span></div>}
  </>;
  const barLine = line ? <p class={cx("s-bar-line", state === "warn" && "s-warn", quiet && "s-quiet")}>
    {line}
    {(status === "paused" && !s.estimate.retrying || status === "unavailable") &&
      <>{" "}<button type="button" class="u-link u-inline" onClick={s.estimate.retry}>{t("ui.search.retry")}</button></>}</p>
    // (the limit's line while waiting: its room, empty, with the classes it had)
    : spare?.line ? <p class={cx(spare.line.cls, "s-room")} style={{height: `${spare.line.h}px`}} aria-hidden="true" /> : "";
  return <div class={cx("s-bar", `s-${state}`, phone && "s-compact", unfolded && "s-open", hidesForm && "s-hides-form")} ref={bar}
              data-estimate={status}>
    {/* (while it is the Tab stop, a group named by what it holds: the count's words and the summary row's, and its
        arrows scroll it) */}
    {together ? <div class={cx("s-unfolded", inBox.below && "s-below")} ref={box} role={stop ? "group" : undefined}
                     aria-labelledby={stop ? `${countId} ${sumId}` : undefined} tabIndex={stop ? 0 : undefined}>
      {list}{receipt}
      <div class="s-facts">{facts}</div>{lineInside && barLine}</div> : list}
    {/* a phone's row of the count: it unfolds the bar (the summary row under it folds it again, and takes the focus:
        this row is not displayed while the bar is unfolded) */}
    {phone && list && <button type="button" class="s-sum s-count" aria-expanded="false" title={t("basic.receipt.toggle")}
                             onClick={() => { setOpen(true); summary.current?.focus(); }}>
      <Icon name="warn" /><span class="u-grow" id={countId}>{t("ui.search.warnings", {count: warnings.length})}</span>
      <Icon name="next" class="s-sum-mark" /></button>}
    {phone && <button type="button" class={cx("s-sum", problem && "s-bad")} aria-expanded={unfolded} ref={summary}
                      aria-disabled={problem ? true : undefined} title={t("basic.receipt.toggle")}
                      onClick={() => { if (problem) return; if (open) fold(); else setOpen(true); }}>
      <span class="u-grow" id={sumId}>{problem || receiptShort(s.resolved, goal, s.rigs.inUse)}</span>
      {/* the side panels' chevron (the tab's of ui/SidePanel.tsx, turned by search.css): it points where the receipt
          goes: up while it is folded, down when it is unfolded above this line */}
      {!problem && <Icon name="next" class="s-sum-mark" />}</button>}
    {/* What a screen reader hears, from a region that stands before the words come: the warnings (each a node of its
        own), and on a phone the receipt, which may be folded away (display: none) */}
    <p class="u-sr" aria-live="polite">
      {heard}{phone && (problem || parts.filter((p) => !p.wide).map((p) => p.text).join(" · "))}</p>
    {s.error && <p class="s-problem s-bar-error" role="alert">{s.error}</p>}
    <SizeWord s={s} phone={phone} keep={spare?.size} />
    {s.km2 !== null ? <div class="s-stat s-stat-area"><b>{fmt(s.km2)} km²</b>{!phone && <span>{t("ui.search.stat_area")}</span>}</div>
      : spare?.area && <div class="s-stat s-stat-area s-room" style={{width: `${spare.area.w}px`, height: `${spare.area.h}px`}} />}
    {!together && facts}
    {!together && receipt}
    {phone && !problem && <button type="button" class="u-btn s-change" onClick={(e) => {
      // Advanced at its top, also when the form was scrolled (the form's column beside this bar)
      const form = e.currentTarget.closest(".c-newsearch, .s-kit")?.querySelector<HTMLElement>(".c-form, .s-c-form");
      fold();
      s.toAdvanced();
      setTimeout(() => form?.scrollTo({top: 0}));
    }}>
      {t("basic.receipt.change")}<Icon name="next" /></button>}
    {!lineInside && barLine}
    <Button kind="primary" large disabled={!s.canStart} onClick={s.start} iconRight="next" class="s-start">
      {t(s.busy ? "ui.search.starting" : "ui.search.start")}</Button>
  </div>;
}

// ---- usage -----------------------------------------------------------------------------------

/** Each meter's number format and unit; its title is ui.usage.<key>. */
const METERS: Record<keyof Usage["usage"], [(v: number) => string, string]> = {
  mpx: [fmt, " km²"], km2: [fmt, " km²"], runs_gb: [fmt, " GB"], jobs_day: [String, ""],
  jobs_active: [String, ""], download_mb: [fmt, " MB"], nominatim: [String, ""],
};

/** The user's quotas as meters ("Area today at 1 m: 3.1 of 250 km²"); without quotas, what is used
 *  (a quota of USAGE counts nothing without it: not shown). */
export function UsageMeters({usage, items = ["mpx", "km2", "runs_gb", "jobs_day", "jobs_active"]}:
                            {usage: Usage | null; items?: (keyof Usage["usage"])[]}) {
  if (!usage) return null;
  const meter = (key: keyof Usage["usage"], item: UsageItem) => {
    const [show, unit] = METERS[key], title = t(`ui.usage.${key}`);
    if (!item || item.used === null) return null;
    const text = item.limit === null ? t("ui.usage.used", {title, used: show(item.used), unit})
      : t("ui.usage.of", {title, used: show(item.used), limit: show(item.limit), unit});
    return <div class="s-meter" key={key} data-usage={key}>
      {item.limit === null ? <span>{text}</span> : <Progress value={item.limit ? item.used / item.limit : 1} label={text} />}
    </div>;
  };
  return <div class="s-meters">
    {items.map((key) => meter(key, usage.usage[key]))}
    {!usage.limited && <span class="u-small s-nolimits">{t("ui.usage.none")}</span>}
  </div>;
}

// ---- the panel -------------------------------------------------------------------------------

export interface SearchPanelProps {
  /** The state from useSearch(), shared with the page's EstimateBar. */
  search: SearchState;
  usage?: Usage | null;            // for the intro's limits
  phone?: boolean;                 // shorter mode labels
}

const TABS = ["basic", "advanced"] as const;

/** The panel of the state `search`. */
export function SearchPanel({search: s, usage, phone}: SearchPanelProps) {
  const intro = useIntro("search", false);  // from its link only (the user's answer of 2026-11-21: Q-F1 b)
  const [ask, setAsk] = useState<ReturnAsk | null>(null);
  const [rig, setRig] = useState<RigAsk | null>(null);
  const tabs = useRef<HTMLDivElement>(null);
  const ids = useId("s-tab");
  const focusTab = (tab: string) => setTimeout(() => tabs.current?.querySelector<HTMLElement>(`[data-tab="${tab}"]`)?.focus());
  const choose = (tab: typeof TABS[number]) => {
    if (tab === s.tab) return;
    if (tab === "advanced") s.toAdvanced();
    else { const asked = s.toBasic(); if (asked) setAsk(asked); }
  };
  // The tabs as WAI-ARIA's (manual activation): ←/→ (Home/End) move the focus between them, Enter or Space (a click)
  // chooses one; the tab not chosen is out of the Tab order
  const key = (e: KeyboardEvent) => {
    const at = TABS.indexOf((e.target as HTMLElement).dataset.tab as typeof TABS[number]);
    const to = e.key === "ArrowRight" ? (at + 1) % TABS.length : e.key === "ArrowLeft" ? (at + TABS.length - 1) % TABS.length
      : e.key === "Home" ? 0 : e.key === "End" ? TABS.length - 1 : -1;
    if (at < 0 || to < 0) return;
    e.preventDefault();
    tabs.current?.querySelector<HTMLElement>(`[data-tab="${TABS[to]}"]`)?.focus();
  };
  // One panel for both tabs: its first and last parts are the tab's own, Where between them is the same element in
  // both (keyed), so a tab switch keeps the place box's text and the map's state
  return <div class="s-panel">
    <div class="u-seg s-tabs" role="tablist" aria-label={t("basic.tabs")} ref={tabs} onKeyDown={key}>
      {TABS.map((tab) => <button type="button" key={tab} role="tab" data-tab={tab} id={`${ids}-${tab}`}
                                 aria-selected={s.tab === tab} aria-controls={`${ids}-panel`} tabIndex={s.tab === tab ? 0 : -1}
                                 class={s.tab === tab ? "u-on" : ""} onClick={() => choose(tab)}>
        {t(`basic.tab.${tab}`)}</button>)}
    </div>
    <SearchIntro state={intro} usage={usage ?? null} />
    <p class="s-intro"><IntroLink state={intro}><Icon name="info" />{t("intro.search.link")}</IntroLink></p>
    <div class="s-pane" role="tabpanel" id={`${ids}-panel`} aria-labelledby={`${ids}-${s.tab}`} data-tab-panel={s.tab}>
      {s.tab === "basic" ? <BasicTop key="basic-top" s={s} /> : <AdvancedTop key="advanced-top" s={s} />}
      <h2 key="where-title" class={cx("u-h", s.tab === "basic" && "s-gap")}>{t("basic.where")}</h2>
      <Where key="where" s={s} phone={phone} />
      {s.tab === "basic"
        ? <BasicBottom key="basic-bottom" s={s} onRig={setRig} onEvery={() => { s.toAdvanced(); focusTab("advanced"); }} />
        : <AdvancedBottom key="advanced-bottom" s={s} onRig={setRig} />}
    </div>
    {rig && <RigWindow s={s} ask={rig} onClose={() => setRig(null)} />}
    {ask && <ReturnDialog s={s} ask={ask} onClose={() => setAsk(null)} />}
  </div>;
}
