// The one lookup combobox of the search panel (docs/code-map/viewer.md): "Go to a place" (PlaceBox) and the two area
// pickers of Where ("Named OSM area", "Limit to": SearchPanel's Where). A name is looked up on Enter only (/api/place:
// Nominatim through the worker, whose usage policy allows no lookups while typing), up to five matches are listed;
// ↑/↓ move through them, Enter or a click picks one, Esc closes the list, typing drops it (and a lookup on its way),
// and leaving the field closes it (the pickers then commit their text: `onCommit`). A row shows the match's first part
// and `detail` under it. On the page's phone layout (`phone`: NewSearch's not wide) the list opens above the field,
// over the map, where the on-screen keyboard does not reach (the user's P9 c, map-start's mock-up v2), placed from the
// field's row (where `position: fixed` lands is measured: iOS Safari with its keyboard up) and capped by the page's top
// bar, again on any scroll and the visual viewport's changes; on a desktop it lies under the field. The field is one
// line (an <input>, cut with "…" while not focused: P3 a).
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
  phone?: boolean;            // the page's phone layout: the list above the field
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

/** The highest a list opened upwards may reach, in the frame of getBoundingClientRect: the page's top bar's bottom, or
 *  the visual viewport's top when that lies lower (a phone's keyboard pans the visual viewport down the page). The
 *  visible top is the document's own rect plus `pageTop` (the visual viewport's offset in the document), which holds
 *  whether client rects follow the layout viewport or the visual one: iOS Safari with its keyboard up (map-start's
 *  phone check) did not match `offsetTop` taken as a client coordinate. */
function topLimit(): number {
  const bar = document.querySelector(".c-subtop, .c-top");  // a focused page's own top bar, else the app's
  const top = bar ? bar.getBoundingClientRect().bottom : 0;
  const view = window.visualViewport;
  return view ? Math.max(top, document.documentElement.getBoundingClientRect().top + view.pageTop) : top;
}

const GAP = 4;  // px between the field and a list opened above it (R7's grid)
const UP_MIN = 96;  // px: the least height of a list opened above its field (the mock-up's floor: about two rows)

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

  const up = open && !!phone;
  // P9 c: on a phone the list stands above the field's row, over the map, as high as the top bar lets it (fixed: the
  // form scrolls under it, so it is placed again on any scroll (the form's, the window's), on the visual viewport's
  // resize and scroll and on the window's resize). Where `position: fixed` puts an offset is measured, not assumed:
  // the list is placed as if fixed counted from the client rects' frame, read back, and moved by the difference. With
  // iOS Safari's keyboard up the two frames differ (map-start's phone check: the list stood about the keyboard's pan
  // above its field). It stays anchored by its bottom, so rows that grow with no event (a late font) grow upwards.
  useLayoutEffect(() => {
    const ul = list.current, box = row.current;
    if (!up || !ul || !box) return;
    const place = () => {
      const r = box.getBoundingClientRect();
      const want = r.top - GAP;  // the list's bottom, in the frame of `r`
      let bottom = document.documentElement.clientHeight - want, left = r.left;
      Object.assign(ul.style, {left: `${left}px`, width: `${r.width}px`, bottom: `${bottom}px`,
                               maxHeight: `${Math.max(UP_MIN, want - topLimit())}px`});
      const l = ul.getBoundingClientRect();  // where those offsets landed, in the frame of `r`
      bottom += l.bottom - want;
      left += r.left - l.left;
      Object.assign(ul.style, {left: `${left}px`, bottom: `${bottom}px`});
    };
    place();
    const scrolled = (e: Event) => { if (e.target !== ul) place(); };  // not the list's own rows scrolling
    const view = window.visualViewport;
    document.addEventListener("scroll", scrolled, {capture: true, passive: true});  // every scroller, the window too
    view?.addEventListener("resize", place);
    view?.addEventListener("scroll", place);
    window.addEventListener("resize", place);
    return () => {
      document.removeEventListener("scroll", scrolled, {capture: true});
      view?.removeEventListener("resize", place);
      view?.removeEventListener("scroll", place);
      window.removeEventListener("resize", place);
      // the same list in the desktop's layout (a window grown past it) lies under its field again
      Object.assign(ul.style, {left: "", width: "", bottom: "", maxHeight: ""});
    };
  }, [up, found, busy]);  // busy: "Looking up…" under the row may still stand at the list's first draw and go a render later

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
    {open && <ul class={up ? "s-placebox-list s-up" : "s-placebox-list"} ref={list} id={`${id}-list`} role="listbox"
                 aria-label={props.listLabel}>
      {found!.map((p, i) => <li key={i} id={`${id}-${i}`} role="option" aria-selected={i === active}
                                class={i === active ? "u-on" : undefined}
                                onMouseDown={(e) => e.preventDefault()} onClick={() => pick(p)}>
        <b>{firstPart(p.name)}</b>
        <span class="u-small">{(props.detail ?? placeDetail)(p)}</span>
      </li>)}
    </ul>}
  </div>;
}
