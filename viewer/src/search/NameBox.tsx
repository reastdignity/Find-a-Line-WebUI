// The one lookup combobox of the search panel (docs/code-map/viewer.md): "Go to a place" (PlaceBox) and the two area
// pickers of Where ("Named OSM area", "Limit to": SearchPanel's Where). A name is looked up on Enter only (/api/place:
// Nominatim through the worker, whose usage policy allows no lookups while typing), up to five matches are listed;
// ↑/↓ move through them, Enter or a click picks one, Esc closes the list, typing drops it (and a lookup on its way),
// and leaving the field closes it (the pickers then commit their text: `onCommit`). A row shows the match's first part
// and `detail` under it. The list lies under the field, in the form's flow, on every screen; on the page's phone layout
// (`phone`: NewSearch's not wide) the form scrolls just enough for it to stand above the on-screen keyboard (the user's
// answer of 2026-11-28 after the iPhone check, in place of mock-up v2's P9 c: a fixed list above the field stood apart
// from it once the form scrolled). The field is one line (an <input>, cut with "…" while not focused: P3 a).
// An own component rather than leaflet-control-geocoder: that one would need an adapter to /api/place all the same,
// brings its own light styles and sits on the map, not in the panel (docs/roadmap.md, the place-name box).

import type { ComponentChildren } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import type { Place } from "../app/api";
import { t } from "../i18n";
import { TOUCH, useMedia } from "../ui/components";
import { Icon } from "../ui/icons";

/** What a NameBox shows under its field, for the bar's line: a list open, "nothing found", or neither. */
export type ListState = "open" | "none" | "";

export interface NameBoxProps {
  id: string;
  text: string;
  setText(text: string): void;
  lookup(q: string): Promise<Place[]>;
  onPick(match: Place): void;
  /** The field left (Tab, a click elsewhere) with this text: the pickers commit it ("Go to a place" has none). */
  onCommit?(text: string): void;
  /** Enter on this text commits it at once, with no lookup (Limit to's box: P6 a). */
  commitsOnEnter?(text: string): boolean;
  placeholder: string;
  placeholderTouch: string;   // no key named on a touch screen
  ariaLabel?: string;         // when no <label for={id}> names the field (the place box)
  listLabel: string;          // the listbox's name (not shown)
  nothingText: string;        // the line of a lookup that found nothing
  icon?: boolean;             // the search icon in the field (the place box; not the pickers: P2 a)
  detail?(match: Place): string;  // a row's second line (default: the place box's)
  phone?: boolean;            // the page's phone layout: the form scrolls an opened list into sight
  onList?(state: ListState): void;
  children?: ComponentChildren;   // beside the field in its row ("Use the map view")
  class?: string;                 // one more class of the box (a hook: "s-within")
}

/** The place box's second line, as before: the rest of the full name and Nominatim's type. */
export const placeDetail = (p: Place) => `${rest(p.name)}${p.type ? ` · ${p.type}` : ""}`;
/** The pickers' second line (P1 c): the kind first (Nominatim's addresstype as it comes, underscores as spaces; left
 *  out when not given), then the rest of the full name. */
export const areaDetail = (p: Place) => [(p.addresstype || "").replace(/_/g, " ").trim(), rest(p.name)]
  .filter(Boolean).join(" · ");
/** The first part of a full name ("Gozo" of "Gozo, Gozo Region, Malta"), and the rest. */
export const firstPart = (name: string) => name.split(",")[0].trim();
const rest = (name: string) => name.split(",").slice(1).join(",").trim();

/** The nearest box around `el` that scrolls its content up and down (the search form), else the page's. */
function scroller(el: HTMLElement): HTMLElement {
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const y = getComputedStyle(p).overflowY;
    if (y === "auto" || y === "scroll") return p;
  }
  return (document.scrollingElement as HTMLElement | null) ?? document.documentElement;
}

/** The part of `box` in sight, in the frame of getBoundingClientRect: its rect cut by the visual viewport, which a
 *  phone's keyboard shortens (and iOS pans down the page: 291 px on the user's iPhone). The visual viewport's top in
 *  that frame is the document's own rect plus `pageTop`, which holds whether client rects follow the layout viewport or
 *  the visual one (they did not match `offsetTop` on that iPhone). */
function inSight(box: HTMLElement): {top: number; bottom: number} {
  const r = box.getBoundingClientRect(), view = window.visualViewport;
  const top = view ? document.documentElement.getBoundingClientRect().top + view.pageTop : 0;
  const bottom = view ? top + view.height : document.documentElement.clientHeight;
  return {top: Math.max(r.top, top), bottom: Math.min(r.bottom, bottom)};
}

const ROOM = 8;  // px left in sight under a list scrolled up (its shadow; R7's grid)

export function NameBox(props: NameBoxProps) {
  const {id, text, setText, lookup, onPick, onCommit, commitsOnEnter, icon, phone, onList} = props;
  const touch = useMedia(TOUCH);
  const [found, setFound] = useState<Place[] | null>(null);  // null: nothing looked up (or closed); []: nothing found
  const [active, setActive] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const asked = useRef(0);  // the newest lookup; older answers are dropped
  const row = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLUListElement>(null);

  const open = !!found && found.length > 0;
  const state: ListState = open ? "open" : found && !found.length ? "none" : "";
  useEffect(() => onList?.(state), [state]);
  useEffect(() => () => onList?.(""), []);  // gone with its field (another mode)

  const lookUp = () => {
    const q = text.trim();
    if (!q || busy) return;
    const n = ++asked.current;
    setBusy(true);
    setError("");
    setFound(null);
    lookup(q).then((places) => {
      if (n !== asked.current) return;
      setFound(places);
      setActive(0);
    }, (e: Error) => {
      if (n === asked.current) { setFound(null); setError(e.message); }
    }).finally(() => { if (n === asked.current) setBusy(false); });
  };

  const pick = (p: Place) => {
    setFound(null);
    onPick(p);
  };

  const onKey = (e: KeyboardEvent) => {
    const rows = open ? found : null;
    if (e.key === "Enter") {
      e.preventDefault();
      if (rows) pick(rows[active]);
      else if (onCommit && commitsOnEnter?.(text)) { setFound(null); onCommit(text); }
      else lookUp();
    } else if (e.key === "Escape" && found) {
      e.preventDefault();
      setFound(null);
    } else if (rows && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      setActive((active + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length);
    }
  };

  const onInput = (value: string) => {
    setText(value);
    setFound(null);
    setError("");
    if (busy) { asked.current++; setBusy(false); }  // the lookup on its way answers a text no longer there
  };

  // On a phone a lookup's list is scrolled into sight with the form, once, when it is drawn and "Looking up…" (above
  // it) has gone: the form moves up by what the list (and ROOM) reaches past the keyboard or the form's own foot, never
  // by more than brings the field's row to the top of what is in sight. Afterwards the list scrolls with the form as
  // any part of it.
  useLayoutEffect(() => {
    const ul = list.current, box = row.current;
    if (!phone || !open || busy || !ul || !box) return;
    const form = scroller(box), sight = inSight(form);
    const by = Math.min(ul.getBoundingClientRect().bottom + ROOM - sight.bottom,
                        box.getBoundingClientRect().top - sight.top);
    if (by > 0) form.scrollTop += by;
  }, [open, busy, found]);

  return <div class={[icon ? "s-placebox" : "s-namebox", props.class].filter(Boolean).join(" ")}>
    <div class="s-name-row" ref={row}>
      <div class={icon ? "s-placebox-input" : "s-name-input"}>
        {icon && <Icon name="search" />}
        <input id={id} class={icon ? "u-input" : "u-input s-name"} type={icon ? "search" : "text"} value={text}
               placeholder={touch ? props.placeholderTouch : props.placeholder} aria-label={props.ariaLabel}
               role="combobox" list={undefined} aria-expanded={open} aria-controls={`${id}-list`}
               aria-activedescendant={open ? `${id}-${active}` : undefined} autocomplete="off" enterkeyhint="search"
               spellcheck={false} onInput={(e) => onInput(e.currentTarget.value)} onKeyDown={onKey}
               onBlur={() => {  // closes the list, drops a lookup on its way (no list under a field left)
                 setFound(null);
                 if (busy) { asked.current++; setBusy(false); }
                 onCommit?.(text);
               }} />
      </div>
      {props.children}
    </div>
    {busy && <p class="s-hint" role="status">{t("ui.search.looking_up")}</p>}
    {error && <p class="s-hint s-placebox-error" role="alert">{error}</p>}
    {state === "none" && <p class="s-hint" role="status">{props.nothingText}</p>}
    {open && <ul class="s-placebox-list" ref={list} id={`${id}-list`} role="listbox" aria-label={props.listLabel}>
      {found!.map((p, i) => <li key={i} id={`${id}-${i}`} role="option" aria-selected={i === active}
                                class={i === active ? "u-on" : undefined}
                                onMouseDown={(e) => e.preventDefault()} onClick={() => pick(p)}>
        <b>{firstPart(p.name)}</b>
        <span class="u-small">{(props.detail ?? placeDetail)(p)}</span>
      </li>)}
    </ul>}
  </div>;
}
