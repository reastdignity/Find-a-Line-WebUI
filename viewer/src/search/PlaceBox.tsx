// The place box of the search panel, "Go to a place": a name looked up on Enter (NameBox, the one lookup combobox),
// up to five places listed; picking one moves the map there and puts the place's first part in the box (the centre of
// a search is still set by a click). `onMoved` tells the search that the user chose where to look (a typed name's
// waiting move to its outline is dropped: the user's P13 a, map-start).

import { useState } from "preact/hooks";
import { api, type Place } from "../app/api";
import type { PlaceMap } from "../app/PlaceMap";
import { t } from "../i18n";
import { firstPart, NameBox } from "./NameBox";

let ids = 0;

export function PlaceBox({place, phone, onMoved}: {place: PlaceMap; phone?: boolean; onMoved?(): void}) {
  const [id] = useState(() => `s-place-${++ids}`);
  const [text, setText] = useState("");

  const pick = (p: Place) => {
    onMoved?.();
    if (p.bbox) place.map.fitBounds([[p.bbox[0], p.bbox[1]], [p.bbox[2], p.bbox[3]]], {maxZoom: 15});
    else place.map.setView([p.lat, p.lon], 15);
    setText(firstPart(p.name));
  };

  return <NameBox id={id} text={text} setText={setText} lookup={(q) => api.places(q).then((r) => r.places)}
                  onPick={pick} placeholder={t("ui.search.place_placeholder")}
                  placeholderTouch={t("ui.search.place_placeholder_touch")} ariaLabel={t("ui.search.place_name")}
                  listLabel={t("ui.search.places")} nothingText={t("ui.search.nothing_found")} icon phone={phone} />;
}
