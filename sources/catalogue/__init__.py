"""The sources, one module per family (a country, or the global datasets), and SOURCES in the order --source auto
tries them.

To add a source: a module of its family here (its services, credits and a list SOURCES of
its Source objects) and the module in FAMILIES, before the sources it should win over."""

from typing import Dict, Tuple

from ..source import Source
from . import austria, canada, czechia, denmark, finland, france, germany, italy, luxembourg, malta, new_zealand, norway, poland, slovakia, spain, switzerland, uk, usa, world
from . import australia
from . import slovenia
from . import arctic
from . import iceland
from . import uruguay
from . import netherlands
from . import faroe
from . import mexico
from . import cyprus
from . import estonia
from . import portugal
from . import brazil
from . import japan
from . import japan_forest
from . import hong_kong
from . import belgium

# Spain's Canary Islands before the rest of Spain, Alaska before the rest of the USA, the global ones last;
# Czechia first: its offline boxes lie inside Poland's and Slovakia's; France before Switzerland, Spain, England,
# Hesse and Luxembourg: their offline boxes reach into France, its own keep clear of their land (the first box
# holding a point wins); Australia (Tasmania and Queensland, each its own region) anywhere before the global
# ones; Slovenia before Austria: Austria's offline box reaches over Triglav; the Arctic (Greenland, Svalbard, Nunavut)
# before Canada: Canada's offline box holds north-western Greenland, and Nunavut's boxes lie inside it; Iceland
# anywhere before the global ones; Uruguay anywhere before the global ones; the Netherlands before Germany:
# North Rhine-Westphalia's and Lower Saxony's offline boxes hold the eastern Netherlands, its own keep clear
# of German land; the Faroe Islands anywhere before the global ones; Mexico before the USA: the usa's offline box
# holds Monterrey, Mexico's keep clear of US land; Cyprus and Estonia anywhere before the global ones; Portugal
# (Madeira) before Spain: Spain's offline box holds Madeira; Brazil (Rio de Janeiro) anywhere before the global ones;
# Japan (Kanagawa, Yamanashi, Tokyo, Shizuoka, Miyagi; Kanagawa and Yamanashi first within it: their offline boxes
# overlap the others' over their own land) anywhere before the global ones; Japan's Forestry Agency sources
# (Mie, Yamagata, Nagano, Hiroshima, Okayama, Toyama, Ishikawa, Niigata, Tokushima: their own family, importing the
# sheet scheme of japan) right
# before it: their offline boxes are cut to their data, Shizuoka's and Yamanashi's rough ones reach over Nagano's land
# (measured 2026-11-28 on a 0.005 degree lattice: Nagano's land going to shizuoka offline 478 points this way round 195,
# Shizuoka's going to nagano 0 against 35; no other pair moves); Hong Kong anywhere before the global ones;
# Belgium (Wallonia) after Luxembourg: Luxembourg's offline box holds Arlon and Martelange, which stay Luxembourg's
# offline (Wallonia's own offline boxes keep off France, Flanders, the Netherlands and Germany)
FAMILIES = (czechia, poland, france, switzerland, slovakia, malta, portugal, spain, mexico, usa, arctic, canada, slovenia, austria, uk, netherlands, germany, italy, luxembourg, denmark, finland, norway, new_zealand, australia, iceland, uruguay, faroe, cyprus, estonia, brazil, japan_forest, japan, hong_kong, belgium, world)
SOURCES: Dict[str, Source] = {s.id: s for family in FAMILIES for s in family.SOURCES}

# Countries whose sources are held off the public site until the user's word (Japan's, the user, 2026-11-28): auto
# never chooses them there, the form offers them to administrators only (web.admin_sources), and the coverage map
# leaves their areas out (tools/coverage_data.py; the local area downloads keep their rows). Locally nothing changes.
# Turning them on: empty this, run tools/coverage_data.py, `node build.mjs` and tools/coverage_media.py readme
HELD_COUNTRIES: Tuple[str, ...] = ("jp",)
HELD_SOURCES: Tuple[str, ...] = tuple(s.id for s in SOURCES.values() if set(s.countries) & set(HELD_COUNTRIES))

# Each area of the coverage map (Source.map_areas: ISO 3166-1 alpha-2 or 3166-2, lower case) by its name for
# Nominatim (`osm:<name>`), checked against the coverage map's outlines: an area download's outline
# (tools/area_rows.py) and the territory of a neighbour's layer (country.territory_specs: the outline its cube is
# cut by, which names the partner of a line across a border). An administrative boundary of the area, larger on a
# coast by the territorial waters (tests/test_area_rows.py::test_every_area_of_the_map_is_a_row)
AREA_NAMES: Dict[str, str] = {
    "at": "Österreich", "au-qld": "Queensland", "au-tas": "Tasmania", "ax": "Åland", "ca": "Canada",
    "ca-bc": "British Columbia", "ca-nu": "Nunavut", "ch": "Schweiz", "cz": "Česko",
    "de-bb": "Brandenburg, Deutschland", "de-be": "Berlin", "de-bw": "Baden-Württemberg", "de-by": "Bayern",
    "de-he": "Hessen", "de-mv": "Mecklenburg-Vorpommern", "de-ni": "Niedersachsen", "de-nw": "Nordrhein-Westfalen",
    "de-rp": "Rheinland-Pfalz", "de-sh": "Schleswig-Holstein", "de-sl": "Saarland", "de-sn": "Sachsen",
    "de-st": "Sachsen-Anhalt", "dk": "Danmark", "es": "España", "es-cn": "Canarias", "fi": "Suomi", "fr": "France",
    "gb-eng": "England", "gb-sct": "Scotland", "gb-wls": "Wales", "gl": "Kalaallit Nunaat", "is": "Ísland",
    "it": "Italia", "it-88": "Sardegna", "it-52": "Toscana",
    "it-bz": "Provincia autonoma di Bolzano", "it-tn": "Provincia autonoma di Trento", "li": "Liechtenstein",
    "lu": "Luxembourg", "mt": "Malta", "no": "Norge", "no-21": "Svalbard", "no-22": "Jan Mayen", "nz": "New Zealand",
    "pl": "Polska", "pr": "Puerto Rico", "si": "Slovenija", "sk": "Slovensko", "us": "United States",
    "us-ak": "Alaska", "vi": "United States Virgin Islands",
    "bl": "Saint-Barthélemy", "fr-gf": "Guyane", "fr-gp": "Guadeloupe", "fr-mq": "Martinique",
    "mf": "Saint-Martin (France)", "pm": "Saint-Pierre-et-Miquelon", "au": "Australia", "uy": "Uruguay",
    "nl": "Nederland", "nl-bq1": "Bonaire, Nederland", "nl-bq2": "Saba, Nederland", "nl-bq3": "Sint Eustatius, Nederland",
    "fo": "Føroyar", "mx": "México", "cy": "Κύπρος", "ee": "Eesti", "pt-30": "Madeira, Portugal",
    "it-23": "Valle d'Aosta", "gb-nir": "Northern Ireland", "br": "Brasil",
    "de-hh": "Hamburg, Deutschland", "fr-re": "La Réunion", "fr-yt": "Mayotte", "ca-on": "Ontario",
    # The city of Bremen (Nominatim's relation 62559, also for "Bremen, Deutschland"; with the city's overseas port in
    # Bremerhaven, which the source's coverage boxes leave out of a download) and Bremerhaven (relation 62658; the
    # area's code is ours: ISO 3166-2 names neither city; checked 2026-11-16)
    "de-hb": "Freie Hansestadt Bremen", "de-hb-bhv": "Bremerhaven",
    "jp-13": "東京都", "jp-22": "静岡県", "jp-19": "山梨県", "jp-14": "神奈川県", "jp-04": "宮城県",
    "jp-24": "三重県", "jp-06": "山形県", "jp-20": "長野県", "jp-34": "広島県", "jp-33": "岡山県", "jp-17": "石川県",
    "jp-15": "新潟県", "jp-16": "富山県", "jp-36": "徳島県",
    # Madeira's other island groups: Nominatim's municipality and archipelagos (checked 2026-11-15)
    "pt-30-ps": "Porto Santo, Portugal", "pt-30-de": "Ilhas Desertas", "pt-30-se": "Ilhas Selvagens",
    # Hong Kong: its own ISO 3166-1 code on the map (Natural Earth's admin-0 has it; Nominatim names the place "cn"
    # with ISO3166-2-lvl3 CN-HK, the source's region); "Hong Kong" finds the whole territory (relation 20044132),
    # "香港 Hong Kong" Hong Kong Island only (checked 2026-11-16)
    "hk": "Hong Kong",
    # Wallonia: Nominatim's relation 90348 (BE-WAL; checked 2026-11-23)
    "be-wal": "Wallonie"}
