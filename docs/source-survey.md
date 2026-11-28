# Elevation data around the world: a survey of sources (2026-10-31, second pass 2026-11-24, additions 2026-11-28)

What each country or region publishes, how Find-a-Line could get it, under which terms, and how much work each
source would be. It covers Europe, North and Central America with the Caribbean, Oceania (Australia and New
Zealand), South America, Asia and Africa, in two passes: the first on 2026-10-31 (every continent but Africa), the
second on 2026-11-24 (Africa for the first time, and a second look at Asia and South America aimed at what the
first could miss). On 2026-11-28 the Japanese rows and Ceuta's and Melilla's were brought in step with the twelve
Japanese sources built since and with `spain`'s fix of its zeros, and two Japanese rows were added. Poland, Slovakia, Switzerland, Spain, Malta and the USA were sources already at the first pass,
Greece was looked at before (roadmap, "New data sources") and again here; sources built since are named in the
notes. How a source is researched: [data-sources.md](data-sources.md); how many sources could be built and
maintained: [sources-architecture.md](sources-architecture.md).

- **The notes** per country, in the style of the roadmap's "New data sources" (data, access, versions, licence,
  orthophoto, quick tests, fit, open questions, links): [Europe](source-survey/europe.md),
  [North America](source-survey/north-america.md), [Oceania](source-survey/oceania.md),
  [South America](source-survey/south-america.md), [Asia](source-survey/asia.md),
  [Africa](source-survey/africa.md). The second pass of Asia and South America is a section at the end of their
  files; the global and regional models are in Asia's.
- **The rows** as data, one source per line: [source-survey/sources.json](source-survey/sources.json) (the fields
  are described at the end).

## How it was done
- Seventeen groups of countries were researched on 2026-10-31, each by an agent following one brief: the questions
  of [data-sources.md](data-sources.md) §1, the national agencies' own pages and terms, catalogues (INSPIRE,
  data.europa.eu, national CKAN portals, OpenTopography, the AWS Registry of Open Data), and quick read-only tests of
  every source with an automatic access method (§3: capabilities, one request of at most 500 × 500 m, one STAC or
  index page, the header of one file, a window of a COG, an orthophoto tile), with a cap of 50 MB per download.
- A region has a row of its own where it publishes its own data and the national data is weaker or missing
  (Germany's Länder, Italy's regions, Canada's provinces, the UK's nations, Australia's states...). Countries with
  nothing usable have short rows.
- **Priority**: *high* = notable highline terrain, a terrain model of 2 m or finer, terms that allow a public
  non-commercial site, and an automatic way to get it; *medium* = one of these weaker (5 m, partial coverage,
  unclear terms, an account, little terrain); *low* = poor data or little terrain; *none* = nothing better than
  FABDEM. **Effort**: S = an existing class configured, M = a new subclass or index in a known pattern, L = a new
  mechanism (own hosting, archives, composing versions).
- Checked afterwards: every row's fields; 12 endpoints of the top candidates requested again independently
  (Austria, England, Norway, France, Canada, Bavaria, New Zealand, Japan, Shizuoka, Tasmania: all as reported);
  every link (see the end).
- **Limits**: the quick tests are not the data checks of a new source ([regression-tests.md](regression-tests.md),
  "Data checks for a new source": shift against Copernicus, coverage at 5 m, tiles against files), which come with
  the implementation. Terms were read on the agencies' pages, but a person should read them again before a source
  goes public. Several services were down or refused scripts on the day; their rows say so.
- **The second pass** (2026-11-24) was researched in seven groups: North Africa and the Sahel; West and Central
  Africa with the Atlantic islands; East and Southern Africa with the Indian Ocean islands; South America (states,
  provinces, cities, agencies other than the mapping one, and the first pass's watch list); East and Southeast
  Asia; South, Central and West Asia with the Caucasus; and the aggregators and regional models finer than 30 m
  for the three continents. A verdict "nothing open" names the channels tried, or why one was not: the national
  mapping agency and its geoportal; the national open-data portal; states, provinces and big cities; other
  agencies (forestry, water and flood, geology, coast, disaster management, mining, roads, cadastre, statistics);
  universities and research stores (Zenodo, PANGAEA, Figshare); donor-funded mapping (World Bank and GFDRR, the
  development banks, JICA, KOICA, the EU, UN agencies, Open Cities Africa, OpenAerialMap); OpenTopography's
  catalogue by bounding box; the AWS and Azure open-data registries and source.coop; ArcGIS Online items of
  official bodies; searches in the local languages. The notes mark each claim as tested live, read on a page, or
  from a search summary only (never the basis of a "go"). Afterwards the key claims were requested again
  independently: Cabo Verde's WCS, Cape Town's list of services, Yamanashi's bucket, sheets, folders and terms, the
  Forestry Agency's tiles and terms, GEM-15's catalogue, Georgia's record (its non-commercial condition was not
  confirmed), Colombia's two IGAC hosts, Argentina's WFS and Córdoba's WCS; the notes say which. Chile, which the South
  American group could only touch, got a dedicated pass afterwards on the same day (eight groups in all): IDE
  Chile, the ministries and agencies, the regions and cities, research stores.

## Summary

| Continent | high | medium | low | none | rows |
| --- | --- | --- | --- | --- | --- |
| Europe | 14 | 26 | 31 | 23 | 94 |
| North America | 1 | 9 | 16 | 27 | 53 |
| Oceania | 2 | 3 | 3 | 2 | 10 |
| South America | 0 | 3 | 16 | 13 | 32 |
| Asia | 3 | 9 | 15 | 43 | 70 |
| Africa | 0 | 2 | 7 | 62 | 71 |
| World | 0 | 0 | 1 | 0 | 1 |
| All | 20 | 52 | 89 | 170 | 331 |

The first pass had 231 rows (19 high, 41 medium, 63 low, 108 none). The second added 98 (71 of Africa, 17 of Asia,
9 of South America, GEM-15 as World) and replaced 22; Georgia and Armenia, filed under Europe, moved up. On
2026-11-28 two rows were added from the checks before the Japanese builds: Miyagi (`jp-04`, medium) and Kanazawa
city (`jp-17-kanazawa`, low).

- **Europe** has most of the open data, thanks to the High Value Datasets regulation (2023/138): all 16 German
  Länder publish 1 m terrain models, so do Austria, France (0.5 m), the UK's nations, Norway, the Benelux, Czechia
  (2 m), Portugal and many Italian regions. Southeast Europe (Croatia, Romania, Bulgaria, Greece and the Balkans)
  has surveys but little open access yet; Hungary sells its data.
- **North America**: Canada's federal catalogue (HRDEM, OGL-Canada) carries the open lidar of every province as
  1 m terrain and surface models. Mexico has a 5 m lidar terrain model of about half the country behind
  undocumented endpoints. Central America and the Caribbean have almost nothing (the Caribbean Netherlands are the
  exception), Greenland only ArcticDEM.
- **Oceania**: New Zealand publishes a national 1 m composite (DTM and DSM, CC BY 4.0) as COGs; Australia's lidar
  is mostly behind ELVIS's ordering, with Tasmania's 2 m DEM and Queensland's ImageServer as the open ways.
- **South America and Asia**: fine elevation data is mostly restricted (defence or survey laws) or sold. The
  exceptions are Japan (1 m lidar as open tiles, Shizuoka and Tokyo at 0.5 m), Hong Kong (on order at the first
  pass, built since from direct downloads), Colombia (1–2 m in some municipalities), Espírito Santo in Brazil (2 m)
  and Uruguay (2.5 m). In the high mountains of Asia NASA's High Mountain Asia 8 m surface model is the only thing
  better than FABDEM.
- **Africa** (2026-11-24): almost nothing open finer than 30 m. Two candidates of medium priority: **Cabo Verde**
  (a 5 m DTM of every island on an open WCS of the national agency INGT, no licence text: a mail first) and **Cape
  Town** (the City's 2025 lidar: a 2 m DTM served only as pictures, the data on request, then own hosting). The
  rest is project data held by ministries (Sudan's Nile valley lidar, N'Djamena, Nouakchott), research patches
  without highline value (OpenTopography's fault and volcano sets, Kruger's 2018 models) and Rwanda's 10 m model.
  Réunion, Mayotte, the Canaries and Madeira are built sources; Ceuta and Melilla are served by `spain`, with zeros
  to check. Since 2026-11-27 `spain` takes heights of exactly 0 m as no data
  ([Africa's notes](source-survey/africa.md#after-the-survey-spains-zeros-fixed-2026-11-27)).
- **Asia, second pass**: Japan's prefectures and Forestry Agency publish 0.5 m lidar DTMs under CC BY-like terms:
  **Yamanashi** (the whole prefecture as zipped GeoTIFF sheets in a listable bucket: high), Nagano, Kanagawa,
  Toyama, Gifu, Hyogo and the Forestry Agency's eleven areas (medium) and seven more of low priority. Georgia (filed
  under Europe) has a 2016–2017 DEM on a WCS behind a firewall with a non-commercial condition: a mail first. New
  models: NepalDTM v2.1 (8 m) and Google's GEM-15 (15 m, nearly global, CC BY 4.0, void on most walls). Since then
  (2026-11-26 to 2026-11-28) twelve Japanese sources were built: `yamanashi`, `kanagawa`, `miyagi`
  and nine of the Forestry Agency's (`mie`, `yamagata`, `nagano`, `hiroshima`, `okayama`, `ishikawa`, `niigata`,
  `toyama`, `tokushima`); the prefectures' archive sets wait, and a hosted copy of a Japanese set needs an approval
  under the Survey Act's Article 43 ([Asia's notes](source-survey/asia.md#after-the-second-pass-what-the-builds-found-2026-11-26-to-2026-11-28)).
- **South America, second pass**: Argentina's IGN answers again; its 5 m surface model covers Bariloche (Frey,
  Catedral), Los Gigantes and the Cuyo precordillera, but the files come only by mail; Córdoba's WCS of the same
  model works now. IGAC added about 120 municipal DTM services in 2026, the Chicamocha canyon among them, on a host
  that does not answer from abroad. Small finds in Brazil (São Sebastião and Ilhabela 2 m, Niterói's 2019 lidar
  points, Pernambuco's PE3D behind a login, Belo Horizonte 1 m).

## Suggested order
By value for highlining and cost, following [sources-architecture.md](sources-architecture.md), "Recommendation and
steps":
1. **With existing classes**: England (`gb-eng`, WCS, 1 m DTM and DSM), Lower Saxony (`de-ni`, STAC), Austria
   (`at`, windows of 50 km COGs on a fixed grid), Wales (`gb-wls`, one national COG), Saxony-Anhalt (`de-st`, WCS,
   no DSM), Bolzano (`it-bz`, WCS, 2.5 m in the Dolomites, CC0); then Hesse, Mecklenburg-Vorpommern, Luxembourg and
   Denmark (a token).
2. **New parts, each with the sources it unlocks**: France (`fr`, WFS index + WMS-R GeoTIFF, 0.5 m: the largest
   single gain), Norway (`no`, ATOM + windows), Canada (`ca`, STAC + windows: all provinces), the ImageServer reader
   (Czechia, Sicily, Ontario, Queensland, Colombia), New Zealand (`nz`, sheet grid + windows), Metalink (Bavaria,
   Rhineland-Palatinate), zipped grid files (Saxony, Baden-Württemberg), listings (Trento, North Rhine-Westphalia,
   Scotland, British Columbia), Japan's XYZ tiles (`jp`) and Shizuoka's files (`jp-22`), Portugal (`pt`, an account),
   Tasmania (`au-tas`, one COG), ArcticDEM (a gap filler for the Arctic).
3. **Own hosting, only where nothing else works** (as Slovakia): Wallonia (ZIPs of 46–56 GB), Croatia (on request),
   Hong Kong (on order), New South Wales' lidar.

## Sources by continent
"Files found by → read as": how the files of an area are found and how the heights are read (see
[sources-architecture.md](sources-architecture.md), "What the survey changes"); an existing class of `sources.py`
in brackets when the combination is one. "Public site": whether the terms allow a public non-commercial site to
download, cache and show lines derived from the data.

### Europe

| Source | DTM / DSM | Files found by → read as | Licence | Public site | Effort | Priority | Where it matters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Austria (`at`) | 1 m / 1 m | grid → COG windows (`DegreeBlocks`) | CC BY 4.0 | yes | S | high | Alps (Tirol, Salzburg, Kärnten, Steiermark), Wachau and Danube valley… |
| Germany, Niedersachsen (`de-ni`) | 1 m / 1 m | STAC → file (`StacTiles`) | CC BY 4.0 | yes | S | high | Harz (Okertal granite), Ith and Hohenstein (Weserbergland limestone)… |
| Germany, Sachsen-Anhalt (`de-st`) | 1 m / – | grid → WCS (`WcsTiles`) | dl-de/by-2.0 | yes | S | high | Harz: Bodetal (Rosstrappe, Hexentanzplatz), Saale valley limestone… |
| United Kingdom, England (`gb-eng`) | 1 m / 1 m | grid → WCS (`WcsTiles`) | OGL v3 | yes | S | high | Peak District gritstone edges (Stanage, Froggatt, Curbar), Cornwall… |
| United Kingdom, Wales (`gb-wls`) | 1 m / 1 m | one file → COG windows | OGL v3 | yes | S | high | Snowdonia (Llanberis Pass, Ogwen, Cloggy), Pembroke sea cliffs (St… |
| Czechia (`cz`) | 2 m / 2 m | grid → ImageServer | CC BY 4.0 | yes | M | high | sandstone towers of Adršpach-Teplice, Bohemian Paradise (Prachovské… |
| Germany, Baden-Württemberg (`de-bw`) | 1 m / 1 m | grid → file (`DegreeTiles / GridTiles`) | dl-de/by-2.0 | yes | M | high | Swabian Jura (Danube valley at Beuron, Blautal, Lenninger Alb), Black… |
| Germany, Bayern (`de-by`) | 1 m / 0.2 m | Metalink → file | CC BY 4.0 | yes | M | high | Franconian Jura (Pottenstein, Wiesent valley), Danube gorge… |
| Germany, Rheinland-Pfalz (`de-rp`) | 1 m / 1 m | Metalink → file | dl-de/by-2.0 | yes | M | high | Pfälzerwald sandstone towers (Dahner Felsenland, Annweiler)… |
| Germany, Sachsen (`de-sn`) | 1 m / 1 m | grid → file (`DegreeTiles / GridTiles`) | dl-de/by-2.0 | yes | M | high | Elbsandstein (Saxon Switzerland: Bastei, Schrammsteine, Affensteine)… |
| France (`fr`) | 0.5 m / 0.5 m | WFS → WMS-R | Licence Ouverte 2.0 | yes | M | high | Verdon, Calanques, Vercors, Chartreuse, Corsica (Bavella)… |
| Italy, Autonomous Province of Trento (`it-tn`) | 0.5 m / 0.5 m | listing → file | CC BY 4.0 | yes | M | high | Arco and the Sarca valley, Brenta Dolomites, Pale di San Martino, Val… |
| Norway (`no`) | 1 m / 1 m | ATOM → COG windows | CC BY 4.0 | yes | M | high | Kjerag, Preikestolen, Lysefjord, Romsdal, Lofoten, Senja, fjords… |
| Portugal, mainland (Continente) (`pt`) | 0.5 m / 0.5 m | API → file | CC BY 4.0 (account) | yes | M | high | Sintra, Arrabida, Cabo da Roca and Algarve sea cliffs, Serra da… |
| Bulgaria (`bg`) | 1 m / 4 m | grid → WCS (`WcsTiles`) | unclear | unclear | S | medium | Vratsa (Vratsata), Rhodopes gorges (Trigrad), Belogradchik, Kaliakra… |
| Germany, Hessen (`de-he`) | 1 m / 1 m | grid → WCS (`WcsTiles`) | dl-de/zero-2.0 | yes | S | medium | Rhön basalt, Edersee/Kellerwald, Lahn valley, quarries: low-medium |
| Germany, Mecklenburg-Vorpommern (`de-mv`) | 1 m / 1 m | grid → WCS (`WcsTiles`) | CC BY 4.0 | yes | S | medium | Rügen chalk cliffs (Jasmund, ~120 m, crumbling chalk), Baltic cliffs… |
| Denmark (`dk`) | 0.4 m / 0.4 m | grid → WCS (`WcsTiles`) | free terms (token) | yes | S | medium | Mons Klint chalk cliffs, Bornholm granite (Jons Kapel, Hammeren)… |
| Faroe Islands (`fo`) | 10 m / 2 m | one file → COG windows | free terms | yes | S | medium | huge sea cliffs (Vestmanna, Enniberg, Mykines): high terrain |
| Italy, Liguria (`it-42`) | 5 m / 1 m | grid → WCS (`WcsTiles`) | unclear | unclear | S | medium | Finale Ligure (sea and inland crags), Muzzerone, Cinque Terre cliffs… |
| Italy, Autonomous Province of Bolzano / South Tyrol (`it-bz`) | 2.5 m / 2.5 m | grid → WCS (`WcsTiles`) | CC0 | yes | S | medium | Dolomites (Sassolungo, Sella, Tre Cime north side, Odle): very high… |
| Luxembourg (`lu`) | 0.5 m / 0.5 m | one file → COG windows | CC0 | yes | S | medium | Mullerthal sandstone (Berdorf climbing), Sûre/Our valleys: medium |
| Portugal, Azores (Acores) (`pt-20`) | 1 m / 1 m | API → file (as `pt`) | CC BY 4.0 (account) | yes | S | medium | sea cliffs, calderas (Sete Cidades, Faja do Sao Jorge, Flores): medium |
| Sweden (`se`) | 1 m / – | STAC → file (`StacTiles`) | CC BY 4.0 (account) | yes | S | medium | Bohuslan granite, Kullaberg, High Coast (Hoga Kusten), Lapland… |
| Germany, Nordrhein-Westfalen (`de-nw`) | 1 m / 1 m | listing → file | dl-de/zero-2.0 | yes | M | medium | Sauerland (Bruchhauser Steine), Eifel sandstone (Rurtal)… |
| Germany, Thüringen (`de-th`) | 1 m / 1 m | ATOM → file | dl-de/by-2.0 (unconfirmed) | yes | M | medium | Saale valley limestone (Jena Kernberge), Thuringian Forest… |
| Finland (`fi`) | 2 m / – | grid → COG windows (`DegreeBlocks`) | CC BY 4.0 | yes | M | medium | Olhava, Korouoma, Julma-Olkky, Lapland fells; few big cliffs… |
| United Kingdom, Scotland (`gb-sct`) | 0.5 m / 0.5 m | listing → COG windows | OGL v3 | yes | M | medium | Highlands, Glen Coe, Skye (Cuillin), Arran, sea stacks and sea cliffs… |
| Georgia (`ge`) | – / – | grid → WCS (`WcsTiles`) | non-commercial (metadata) | unclear | M | medium | high in the covered part: Katskhi pillar, Chiatura gorge, Okatse and… |
| Ireland (`ie`) | 2 m / 2 m | FeatureServer → file | CC BY 4.0 | yes | M | medium | Cliffs of Moher, Burren, Ailladie, Kerry and Donegal sea cliffs… |
| Iceland (`is`) | 2 m / – | one file → COG windows | open (text unconfirmed) | unclear | M | medium | basalt canyons and sea cliffs (Asbyrgi, Hljodaklettar, Vestrahorn… |
| Italy, Toscana (`it-52`) | 1 m / 1 m | WFS → file (`SheetTiles`) | CC BY 4.0 / CC BY-SA 3.0 | yes | M | medium | Apuan Alps (marble cliffs), Elba and Argentario sea cliffs: high |
| Italy, Sicilia (`it-82`) | 2 m / – | grid → ImageServer | unclear | unclear | M | medium | San Vito lo Capo, Monte Pellegrino (Palermo), Cava d'Ispica, Etna… |
| Slovenia (`si`) | 1 m / – | listing → file | attribution (unconfirmed) | unclear | M | medium | Julian Alps, Osp / Mišja peč, Kamnik-Savinja Alps, Soča gorges: very… |
| Belgium, Wallonia (`be-wal`) | 0.5 m / 0.5 m | own copy → own copy | CC BY 4.0 | yes | L | medium | Meuse valley (Freyr, Dinant, Marche-les-Dames), Ourthe and Amblève… |
| Croatia (`hr`) | 1 m / 1 m | own copy → own copy | DGU licence (a clause) | unclear | L | medium | Paklenica, Omiš/Cetina, Dalmatian sea cliffs, Velebit, Biokovo: very… |
| Italy (`it`) | 1 m / 1 m | WFS → manual | CC BY 4.0 | unclear | L | medium | Coasts (Liguria, Sardinia, Sicily, Campania) and river gorges; little… |
| Italy, Valle d'Aosta (`it-23`) | 2 m / – | - → manual | CC BY 4.0 | unclear | L | medium | Aosta valley crags, Gran Paradiso, Monte Bianco side valleys: high |
| Italy, Friuli-Venezia Giulia (`it-36`) | 0.5 m / 0.5 m | - → manual | unclear | unclear | L | medium | Julian and Carnic Alps, Dolomiti Friulane, Val Rosandra (Trieste… |
| Romania (`ro`) | 0.5 m / – | - → manual | OGL-ROU | yes | L | medium | Bicaz gorge, Cheile Turzii, Carpathian limestone (Piatra Craiului… |

<details><summary>54 sources of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| Armenia (`am`) | – / – | WMS-only | WMS capabilities: Fees none, AccessConstraints… | low |
| Finland, Aland (`ax`) | 2 m / – | vsicurl-COG, WCS, API-key | CC BY 4.0 | low |
| Cyprus (`cy`) | 5 m / – | portal-manual | not stated (DLS disclaimer); the Zenodo mirror… | low |
| Germany, Brandenburg (`de-bb`) | 1 m / – | index+files, WCS | Datenlizenz Deutschland Namensnennung 2.0… | low |
| Germany, Berlin (`de-be`) | 1 m / – | ATOM | Datenlizenz Deutschland – Zero – Version 2.0… | low |
| Germany, Bremen (`de-hb`) | 1 m / – | archives, ATOM | CC BY 4.0, credit 'Landesamt GeoInformation… | low |
| Germany, Hamburg (`de-hh`) | 1 m / – | archives | Datenlizenz Deutschland – Namensnennung – Version… | low |
| Germany, Schleswig-Holstein (`de-sh`) | 1 m / 0.2 m | index+files | CC BY 4.0: 'Jede Nutzung ist unter den… | low |
| Germany, Saarland (`de-sl`) | 1 m / – | WMS-only | dl-de/by-2.0 per DGM1 metadata (©LVGL 2022)… | low |
| Estonia (`ee`) | 1 m / 1 m | index+files, vsicurl-COG | Maa- ja Ruumiamet open data licence (2025): free… | low |
| United Kingdom, Northern Ireland (`gb-nir`) | 10 m / 1 m | archives | Open Government Licence (OpenDataNI license_title… | low |
| Italy, Piemonte (`it-21`) | 5 m / – | portal-manual | unclear | low |
| Italy, Lombardia (`it-25`) | 5 m / – | portal-manual | unclear | low |
| Italy, Veneto (`it-34`) | 5 m / – | portal-manual, WMS-only | IODL 2.0 | low |
| Italy, Emilia-Romagna (`it-45`) | 5 m / – | WCS | CC BY 4.0 for the 2023 flood DTM; 5x5 DTM unclear | low |
| Italy, Umbria (`it-55`) | – / – | none | unclear | low |
| Italy, Marche (`it-57`) | – / – | none | unclear | low |
| Italy, Lazio (`it-62`) | – / – | portal-manual | unclear | low |
| Italy, Abruzzo (`it-65`) | – / – | none | unclear | low |
| Italy, Molise (`it-67`) | – / – | none | unclear | low |
| Italy, Campania (`it-72`) | – / – | none | unclear | low |
| Italy, Puglia (`it-75`) | – / – | portal-manual | unclear | low |
| Italy, Basilicata (`it-77`) | – / – | portal-manual | unclear | low |
| Italy, Calabria (`it-78`) | – / – | none | unclear | low |
| Italy, Sardegna (`it-88`) | 1 m / 1 m | WCS, portal-manual | unclear (metadata 'Other restrictions', keyword… | low |
| Italy, TINITALY 10 m (national fallback) (`it-tinitaly`) | 10 m / – | archives | CC BY 4.0 | low |
| Latvia (`lv`) | 20 m / – | portal-manual | CC BY 4.0 (LGIA open data page) | low |
| Monaco (`mc`) | 0.5 m / 0.5 m | WMS-only, index+files | Licence Ouverte 2.0 (IGN's data) | low |
| Netherlands (`nl`) | 0.5 m / 0.5 m | WCS, ATOM, vsicurl-COG | CC0 1.0 (AHN open data) | low |
| Portugal, Madeira (`pt-30`) | 5 m / – | on-request | not specified (dados.gov.pt: 'License Not… | low |
| Svalbard and Jan Mayen (`sj`) | 5 m / – | ATOM, archives | CC BY 4.0 | low |
| Andorra (`ad`) | – / – | portal-manual | Avis legal: private and personal use only… | none |
| Albania (`al`) | – / – | WMS-only | unclear; files on request | none |
| Azerbaijan (`az`) | – / – | none | – | none |
| Bosnia and Herzegovina (`ba`) | – / – | none | not published | none |
| Belgium, Brussels-Capital (`be-bru`) | – / – | archives | UrbIS open data licence | none |
| Belgium, Flanders (`be-vlg`) | 1 m / 1 m | WCS, archives | Modellicentie Gratis Hergebruik (Flemish open… | none |
| Belarus (`by`) | – / – | none | none open | none |
| Germany (`de`) | 1 m / 1 m | on-request | fee licence through ZSGT (AdV fee rules); free… | none |
| Guernsey (`gg`) | – / – | none | Digimap Guernsey data are licensed commercially | none |
| Gibraltar (`gi`) | – / – | none | – | none |
| Greece (`gr`) | 1 m / 1 m | none | not published | none |
| Hungary (`hu`) | – / – | on-request | paid (Lechner geoshop, Envimap shop); no open… | none |
| Isle of Man (`im`) | – / – | on-request | commercial (Bluesky Mapshop since 2016) | none |
| Jersey (`je`) | – / – | none | – | none |
| Lithuania (`lt`) | 5 m / – | on-request | per-package licence; release restricted 'due to… | none |
| Moldova (`md`) | 5 m / – | WMS-only | unclear | none |
| Montenegro (`me`) | – / – | none | not published | none |
| North Macedonia (`mk`) | – / – | on-request | paid product | none |
| Serbia (`rs`) | 5 m / – | on-request | not open (OSM community: laws and project… | none |
| San Marino (`sm`) | – / – | none | unclear | none |
| Ukraine (`ua`) | – / – | none | no open elevation data; geodata restricted under… | none |
| Vatican City (`va`) | – / – | none | – | none |
| Kosovo (`xk`) | – / – | none | not published | none |

</details>

### North America

| Source | DTM / DSM | Files found by → read as | Licence | Public site | Effort | Priority | Where it matters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Canada (`ca`) | 1 m / 1 m | STAC → COG windows | OGL-Canada | yes | M | high | Squamish / Sea-to-Sky, Bow Valley (Canmore), Niagara Escarpment, Bon… |
| Canada, Alberta (`ca-ab`) | 1 m / 1 m | STAC → COG windows (as `ca`) | OGL-Canada | yes | S | medium | Bow Valley / Canmore, Kananaskis, Rockies: very high |
| Canada, Newfoundland and Labrador (`ca-nl`) | 1 m / 1 m | STAC → COG windows (as `ca`) | OGL-Canada | yes | S | medium | Newfoundland sea cliffs, Gros Morne fjords: high (coverage partial) |
| Canada, Quebec (`ca-qc`) | 1 m / 1 m | STAC → COG windows (as `ca`) | OGL-Canada / CC BY 4.0 | yes | S | medium | Val-David, Saguenay fjord, Gaspesie (Perce), Charlevoix: very high |
| Arctic (multi-country), all land north of ~60 N + Alaska (Greenland, Iceland, Norway N of ~60, Sweden, Finland, Svalbard, Canada N of 60, Russia) (`arcticdem`) | – / 2 m | STAC → COG windows | CC BY 4.0 | yes | M | medium | Greenland fjords, Lofoten/Senja (N Norway), Iceland, Svalbard, Baffin… |
| Caribbean Netherlands, Bonaire, Sint Eustatius, Saba (`bq`) | 0.5 m / 0.5 m | grid → WCS (`WcsTiles`) | CC BY 4.0 | yes | M | medium | Saba (sea cliffs, steep volcano), Statia (The Quill crater): medium… |
| Canada, British Columbia (`ca-bc`) | 1 m / 1 m | listing → COG windows | OGL-BC | yes | M | medium | Squamish Chief, Sea-to-Sky, Skaha, Gwaii Haanas coast: very high |
| Canada, Ontario (`ca-on`) | 0.5 m / 0.5 m | grid → ImageServer | OGL-Ontario | yes | M | medium | Niagara Escarpment (Lion's Head, Bruce Peninsula), Bon Echo, Lake… |
| Greenland (`gl`) | – / 2 m | STAC → COG windows (as `arcticdem`) | CC BY 4.0 | yes | M | medium | Tasermiut fjord (Ketil, Ulamertorsuaq), Uummannaq, Sermersooq/East… |
| Mexico (`mx`) | 5 m / 5 m | API → file | INEGI free use | yes | M | medium | El Potrero Chico, Huasteca and El Salto (Nuevo Leon), El Chico… |

<details><summary>43 sources of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| Saint-Barthelemy (France) (`bl`) | – / – | unclear | Licence Ouverte Etalab 2.0 (if IGN covers it) | low |
| Canada, Manitoba (`ca-mb`) | 1 m / 1 m | STAC, vsicurl-COG | OGL - Canada | low |
| Canada, New Brunswick (`ca-nb`) | 1 m / 1 m | ImageServer, index+files | Open Government Licence (GeoNB) | low |
| Canada, Nova Scotia (`ca-ns`) | 1 m / 1 m | portal-manual | unclear (NS open / unrestricted licence PDFs) | low |
| Canada, Northwest Territories (`ca-nt`) | 1 m / 1 m | STAC, vsicurl-COG | OGL - Canada | low |
| Canada, Nunavut (`ca-nu`) | 1 m / 2 m | STAC, vsicurl-COG | OGL - Canada (ArcticDEM part: PGC terms… | low |
| Canada, Prince Edward Island (`ca-pe`) | 1 m / 1 m | STAC, vsicurl-COG | OGL - Canada | low |
| Canada, Saskatchewan (`ca-sk`) | 1 m / 1 m | STAC, vsicurl-COG | OGL - Canada | low |
| Canada, Yukon (`ca-yt`) | 1 m / 1 m | STAC, vsicurl-COG | OGL - Canada | low |
| Global, FathomDEM and GEDTM30 (newer global DTMs) (`fathomdem`) | 30 m / – | on-request, vsicurl-COG | FathomDEM CC BY-NC-SA 4.0 (as FABDEM); GEDTM30 CC… | low |
| Guadeloupe (France) (`gp`) | – / – | unclear | Licence Ouverte Etalab 2.0 (if IGN covers it) | low |
| Haiti (`ht`) | 1.5 m / – | vsicurl-COG, portal-manual | not provided (OpenTopography: 'Not Provided'… | low |
| Saint-Martin (France) (`mf`) | – / – | unclear | Licence Ouverte Etalab 2.0 (if IGN covers it) | low |
| Martinique (France) (`mq`) | – / – | unclear | Licence Ouverte Etalab 2.0 (if IGN covers it) | low |
| Saint-Pierre-et-Miquelon (France) (`pm`) | – / – | unclear | Licence Ouverte Etalab 2.0 (if IGN covers it) | low |
| Saint Vincent and the Grenadines (`vc`) | 0.6 m / – | portal-manual | CC0 1.0 | low |
| Antigua and Barbuda (`ag`) | – / – | none | – | none |
| Anguilla (`ai`) | – / – | none | – | none |
| Aruba (`aw`) | – / – | none | – | none |
| Barbados (`bb`) | – / – | none | – | none |
| Bermuda (`bm`) | – / – | none | – | none |
| Bahamas (`bs`) | – / – | none | – | none |
| Belize (`bz`) | – / – | none | – | none |
| Costa Rica (`cr`) | – / – | none | – | none |
| Cuba (`cu`) | – / – | none | – | none |
| Curacao (`cw`) | – / – | none | – | none |
| Dominica (`dm`) | – / – | none | – | none |
| Dominican Republic (`do`) | – / – | none | – | none |
| Grenada (`gd`) | – / – | none | – | none |
| Guatemala (`gt`) | – / – | none | – | none |
| Honduras (`hn`) | – / – | none | – | none |
| Jamaica (`jm`) | – / – | none | – | none |
| Saint Kitts and Nevis (`kn`) | – / – | none | – | none |
| Cayman Islands (`ky`) | – / – | none | – | none |
| Saint Lucia (`lc`) | – / – | none | – | none |
| Montserrat (`ms`) | – / – | none | – | none |
| Nicaragua (`ni`) | – / – | none | – | none |
| Panama (`pa`) | – / – | none | – | none |
| El Salvador (`sv`) | – / – | none | – | none |
| Sint Maarten (`sx`) | – / – | none | – | none |
| Turks and Caicos (`tc`) | – / – | none | – | none |
| Trinidad and Tobago (`tt`) | – / – | none | – | none |
| British Virgin Islands (`vg`) | – / – | none | – | none |

</details>

### Oceania

| Source | DTM / DSM | Files found by → read as | Licence | Public site | Effort | Priority | Where it matters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Australia, Tasmania (`au-tas`) | 2 m / – | one file → COG windows | CC BY 3.0 AU | yes | S | high | Tasman Peninsula sea cliffs (Cape Hauy, Totem Pole, Cape Pillar, Cape… |
| New Zealand (`nz`) | 1 m / 1 m | grid → COG windows (`DegreeBlocks`) | CC BY 4.0 | yes | M | high | very high: Castle Hill / Kura Tawhiti, Paynes Ford, Whanganui Bay and… |
| Australia (`au`) | 5 m / – | one file → COG windows | CC BY 4.0 | yes | M | medium | Blue Mountains, Grampians, Arapiles, Tasman Peninsula, Frog Buttress… |
| Australia, Queensland (`au-qld`) | 0.5 m / – | grid → ImageServer | CC BY-SA | yes | M | medium | Frog Buttress (Mt French), Glass House Mountains, Kangaroo Point… |
| Australia, New South Wales (`au-nsw`) | 1 m / – | own copy → own copy | CC BY 4.0 | yes | L | medium | Blue Mountains (Katoomba, Blackheath, Mount Victoria, Grose Valley)… |

<details><summary>5 sources of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| Australia, Australian Capital Territory (`au-act`) | 1 m / – | portal-manual | CC BY 4.0, '(c) Australian Capital Territory and… | low |
| Australia, South Australia (`au-sa`) | 1 m / 1 m | portal-manual | CC BY 4.0 ('LiDAR classified point clouds and… | low |
| Australia, Victoria (`au-vic`) | 1 m / – | API-key, on-request | 1 m: licensed, fees (Data Access Licence… | low |
| Australia, Northern Territory (`au-nt`) | 5 m / – | archives | CC BY 4.0 | none |
| Australia, Western Australia (`au-wa`) | 5 m / – | on-request | Landgate Personal Use Licence / fees | none |

</details>

### South America

| Source | DTM / DSM | Files found by → read as | Licence | Public site | Effort | Priority | Where it matters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Argentina (`ar`) | 5 m / 5 m | WFS → own copy | IGN terms (credit) | unclear | M | medium | Bariloche: Frey, Catedral (towers above the tree line), Valle… |
| Brazil, Espirito Santo (`br-es`) | 2 m / 2 m | grid → COG windows (`DegreeBlocks`) | unclear | unclear | M | medium | Pedra Azul, Forno Grande, Pancas |
| Colombia (`co`) | 1 m / 12 m | FeatureServer → ImageServer | unclear (CC BY 4.0?) | unclear | L | medium | Chicamocha canyon / Mesa de los Santos (if 1-2 m): high; Suesca town… |

<details><summary>29 sources of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| South America (`anadem`) | 30 m / – | API-key | CC BY 4.0 | low |
| Argentina, Cordoba (`ar-x`) | – / 5 m | WCS | IDECOR terms not found; layer says it is IGN data… | low |
| Brazil, Bahia: Salvador (city) (`br-ba-salvador`) | – / – | index+files | 'Fica impedido o usuario de comercializar os… | low |
| Brazil, Belo Horizonte (municipality) (`br-mg-bh`) | 1 m / – | vsicurl-COG | CC BY 4.0 on Zenodo; source terms 'TODO: confirm'… | low |
| Brazil, Pernambuco (`br-pe`) | 1 m / 1 m | portal-manual | unclear | low |
| Brazil, Rio de Janeiro (city) (`br-rj`) | 5 m / – | WMS-only, on-request | IPP items: 'uso publico, citadas as fontes e sem… | low |
| Brazil, Rio de Janeiro: Niteroi (city) (`br-rj-niteroi`) | 1 m / 1 m | index+files | not found | low |
| Brazil, Santa Catarina (`br-sc`) | 1 m / 1 m | portal-manual | unclear | low |
| Brazil, Sao Paulo (state) (`br-sp`) | 5 m / 5 m | WCS | unclear | low |
| Brazil, Sao Paulo: Sao Sebastiao and Ilhabela (`br-sp-sao-sebastiao`) | 2 m / – | archives, vsicurl-COG | CC BY 4.0 (Zenodo); cite Coelho et al. 2026… | low |
| Chile, Isla de Pascua (Rapa Nui) and Archipielago Juan Fernandez (`cl-vs`) | 2 m / – | portal-manual | not stated in the record or its ISO XML; the IDE… | low |
| Colombia, Antioquia: Medellin (city) (`co-ant-medellin`) | 1 m / 1 m | portal-manual | unclear; CC BY-SA 4.0 per the text of a third… | low |
| Colombia, Bogota D.C. (`co-dc`) | 1 m / – | WCS, on-request | unclear; CC BY 4.0 per the text of a third… | low |
| Ecuador (`ec`) | 3 m / – | portal-manual, on-request | contradictory (CC BY-SA vs CC BY-NC-SA 4.0) | low |
| France, French Guiana (`gf`) | 1 m / – | WMS-only, archives | Licence Ouverte / Etalab 2.0 | low |
| Uruguay (`uy`) | 2.5 m / 0.1 m | index+files, vsicurl-COG | Licencia de Datos Abiertos - Uruguay (v0.1)… | low |
| Bolivia (`bo`) | – / – | none | – | none |
| Brazil (`br`) | 20 m / 20 m | index+files, archives | unclear: no licence file in the folder (IBGE… | none |
| Brazil, Distrito Federal (`br-df`) | – / – | none | – | none |
| Brazil, Minas Gerais (`br-mg`) | 30 m / – | WCS | – | none |
| Brazil, Parana (`br-pr`) | – / – | none | – | none |
| Brazil, Rio Grande do Sul (`br-rs`) | 2.5 m / 2.5 m | archives | 'Os dados foram cedidos para uso da UFRGS.… | none |
| Chile (`cl`) | 12.5 m / – | portal-manual | not stated per dataset; datos.gob.cl lists the… | none |
| Falkland Islands (`fk`) | – / – | none | – | none |
| Guyana (`gy`) | – / – | none | – | none |
| Peru (`pe`) | – / – | none | – | none |
| Paraguay (`py`) | – / – | none | – | none |
| Suriname (`sr`) | – / – | none | – | none |
| Venezuela (`ve`) | – / – | none | – | none |

</details>

### Asia

| Source | DTM / DSM | Files found by → read as | Licence | Public site | Effort | Priority | Where it matters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Japan, Yamanashi (山梨県点群データ, whole prefecture) (`jp-19`) | 0.5 m / 0.5 m | listing → file (`S3SheetSets`) | CC BY 4.0 / ODbL | yes | S | high | Mizugaki (granite domes and towers), Hōōzan / Kai-Komagatake… |
| Japan (`jp`) | 1 m / – | grid → XYZ tiles | GSI terms (attribution) | unclear | M | high | Ogawayama / Mizugaki (granite domes), Jogasaki sea cliffs (Izu)… |
| Japan, Shizuoka (VIRTUAL SHIZUOKA) (`jp-22`) | 0.5 m / – | grid → file (`DegreeTiles / GridTiles`) | CC BY 4.0 / ODbL | yes | M | high | Jogasaki sea cliffs (Izu, a known highline spot), Izu coast, Fuji… |
| Hong Kong (`hk`) | 0.5 m / 0.5 m | API → file (`CellSheetTiles`) | CSDI terms | yes | S | medium | Lion Rock, Kowloon Peak, Shek O, Tung Lung Chau, Lantau |
| Japan, Miyagi (【宮城県】3次元点群データ, 1 m grid) (`jp-04`) | 1 m / – | API → file (`CellSheetTiles`) | CC BY 4.0 | yes | M | medium | Banji-iwa's rock walls (the Futakuchi gorge, 87 deg in the data), Zao… |
| Japan, Tokyo (Tokyo Digital Twin point clouds) (`jp-13`) | 0.5 m / – | listing → file | CC BY | yes | M | medium | Okutama gorges and crags (Hatonosu, Mitake), Izu Islands sea cliffs… |
| Japan, Kanagawa (3次元点群データ, grid 0.5 m) (`jp-14`) | 0.5 m / – | listing → file | CC BY 4.0 | yes | M | medium | Yugawara Makuiwa (a major crag), Tanzawa, Hakone, Miura coast: medium |
| Japan, Toyama (数値標高モデル DEM 0.5m) (`jp-16`) | 0.5 m / – | API → ZIP members (`ZipMemberTiles`) | Toyama terms (CC BY-compatible) | yes | M | medium | Tsurugi / Tateyama alpine walls (DEM1A 69% valid at Tsurugi), Kurobe… |
| Japan, Nagano (長野県 0.5mDEM, 12 regional ZIPs) (`jp-20`) | 0.5 m / – | listing → ZIP members (`ZipMemberTiles`) | CC BY | yes | M | medium | Nagano's alps and gorges where the survey reached private forest… |
| Japan, Gifu (航空レーザ測量成果オープンデータ, 0.5 m grid since 2025-09-01) (`jp-21`) | 0.5 m / – | - → manual | unknown | unclear | M | medium | Hida alps (Hotaka west face), Gifu granite crags (Kasagi?)… |
| Japan, Forestry Agency processed lidar DEMs (林野庁加工): planning areas and disaster surveys (`jp-rinya`) | 0.5 m / – | API → COG windows (`FileBlocks`) | PDL1.0 | yes | M | medium | Gozaisho (Mie), Tokushima Oboke/Iya gorge, Inadani (Central/Southern… |
| Japan, Hyogo (whole prefecture 1 m 2010-2018; 0.5 m 2021-2022 and 2025) (`jp-28`) | 0.5 m / 0.5 m | own copy → own copy | CC BY 4.0 | yes | L | medium | Rokko (Kobe) crags, Hyogo's Tajima coast (Sea of Japan cliffs)… |

<details><summary>58 sources of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| High Mountain Asia (kg, kz, tj, uz, af, pk, in, np, bt, cn), lat 26-46 N, lon 67-103 E, mountain areas (`hma`) | – / 8 m | API-key, index+files | UseConstraints (CMR): cite per NSIDC and 'follow… | low |
| Japan, Hokkaido (航空レーザー測量ポータル: 28 project areas) (`jp-01`) | 2 m / – | index+files | CC BY (CKAN) | low |
| Japan, Tochigi (数値標高モデル 0.5m) (`jp-09`) | 0.5 m / – | archives, XYZ tiles | CC BY (CKAN) | low |
| Japan, Ishikawa, Kanazawa city (172014_dtm_forest: the city's forests, 0.5 m) (`jp-17-kanazawa`) | 0.5 m / – | index+files | the catalogue's licence field cc-by; terms not… | low |
| Japan, Kyoto (数値標高モデル DEM 0.5m) (`jp-26`) | 0.5 m / – | archives | PDL1.0 with Kyoto's notes (2025-03-10) | low |
| Japan, Tottori (数値標高モデル 0.5m) (`jp-31`) | 0.5 m / – | archives, XYZ tiles | 公共データ利用規約 第1.0版 (PDL1.0, CC BY 4.0 compatible)… | low |
| Japan, Hiroshima (DoboX 3次元点群データ_オープン: grid, contours, ortho) (`jp-34`) | – / – | portal-manual | CC BY 4.0 (resource pages: 'クリエイティブ・コモンズ表示'… | low |
| Japan, Ehime (数値標高モデル 0.5m) (`jp-38`) | 0.5 m / – | archives | Ehime terms, CC BY 4.0 compatible ('CC BY… | low |
| Japan, Kochi (数値標高モデル 0.5m) (`jp-39`) | 0.5 m / – | archives, XYZ tiles | Kochi terms (CC BY in CKAN) | low |
| Sri Lanka (`lk`) | 20 m / 0.5 m | archives | Creative Commons Attribution 4.0 (CKAN… | low |
| Malaysia (`my`) | – / – | on-request | unclear (archive listing; JUPEM terms: restricted… | low |
| Nepal, NepalDTM v2.1 (a research model) (`np-nepaldtm`) | 8 m / 8 m | archives, vsicurl-COG | CC BY 4.0 | low |
| Philippines (`ph`) | 1 m / 1 m | index+files, on-request | Taal: provisional 'CC-SA-BY' (unchanged; the… | low |
| Taiwan (`tw`) | 20 m / 20 m | archives | 政府資料開放授權條款-第1版 (Open Government Data License v1… | low |
| Taiwan, Hualien County: Taroko Gorge (Liwu River); also other Central Range rivers in the same dataset (`tw-hua`) | – / – | index+files | CC BY 4.0 (dataset page); OpenTopography Terms… | low |
| United Arab Emirates (`ae`) | – / – | none | – | none |
| Afghanistan (`af`) | – / – | none | no open national DEM (USGS's 2013 Afghanistan… | none |
| Bangladesh (`bd`) | – / – | none | no open DEM found | none |
| Bahrain (`bh`) | – / – | none | – | none |
| Brunei (`bn`) | – / – | none | – | none |
| Bhutan (`bt`) | – / – | on-request | unclear (third-party metadata says free for… | none |
| China (`cn`) | – / – | none | classified under 测绘地理信息管理工作国家秘密范围的规定 (2020)… | none |
| Indonesia (`id`) | 8 m / – | portal-manual | unclear - no terms found for the DEM | none |
| Israel (`il`) | 25 m / 1 m | on-request | MAPI: copyright, uses by request to the Survey's… | none |
| India (`in`) | 10 m / 30 m | portal-manual, on-request | SoI: single-user licence, Rs 3300 per sheet… | none |
| Iraq (`iq`) | – / – | none | – | none |
| Iran (`ir`) | – / – | WMS-only | unclear | none |
| Jordan (`jo`) | 900 m / – | on-request | sale | none |
| Kyrgyzstan (`kg`) | – / – | none | no open national DEM; CAIAG's ASTER-based layers… | none |
| Cambodia (`kh`) | – / – | none | – | none |
| North Korea (`kp`) | – / – | none | – | none |
| South Korea (`kr`) | 90 m / – | portal-manual, on-request | data.go.kr: free, '이용허락범위 제한 없음' for the public… | none |
| Kuwait (`kw`) | – / – | none | – | none |
| Kazakhstan (`kz`) | – / – | none | no open DEM found; topographic data of the… | none |
| Laos (`la`) | – / – | none | – | none |
| Laos, Luang Prabang (town, 9.4 x 7.4 km) (`la-lp`) | 0.3 m / – | index+files | Open Database License (ODbL) | none |
| Lebanon (`lb`) | – / – | none | – | none |
| Myanmar (`mm`) | – / – | none | – | none |
| Mongolia (`mn`) | – / – | none | – | none |
| Macau (`mo`) | – / – | none | – | none |
| Maldives (`mv`) | – / – | none | no open DEM found | none |
| Nepal (`np`) | 1 m / – | on-request | unclear; Survey Department sells maps and data… | none |
| Oman (`om`) | – / – | on-request | defence agency; terms of a request unclear | none |
| Pakistan (`pk`) | – / – | none | no open DEM; only the 30 arc-second Global Map… | none |
| Palestine (`ps`) | – / – | none | – | none |
| Qatar (`qa`) | – / – | none | – | none |
| Russia (`ru`) | – / – | none | large-scale relief is restricted: Federal Law… | none |
| Saudi Arabia (`sa`) | – / – | on-request | GEOSA open data: 'without technical, financial… | none |
| Singapore (`sg`) | – / – | on-request | SLA licensing (government and research projects) | none |
| Syria (`sy`) | – / – | none | – | none |
| Thailand (`th`) | – / – | none | – | none |
| Tajikistan (`tj`) | – / – | none | no open DEM found | none |
| Timor-Leste (`tl`) | – / – | none | – | none |
| Turkmenistan (`tm`) | – / – | none | no open DEM found | none |
| Turkey (`tr`) | 30 m / – | on-request | sale (HGM, İBB); CBSGM/ULASAV open data licence… | none |
| Uzbekistan (`uz`) | – / – | none | no open DEM found | none |
| Vietnam (`vn`) | – / – | none | – | none |
| Yemen (`ye`) | – / – | none | – | none |

</details>

### Africa

| Source | DTM / DSM | Files found by → read as | Licence | Public site | Effort | Priority | Where it matters |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Cabo Verde (`cv`) | 5 m / – | grid → WCS (`WcsTiles`) | none stated | unclear | M | medium | Santo Antao (ribeiras: Torre, Paul, Garca; 1000 m walls), Fogo… |
| South Africa, City of Cape Town (`za-wc`) | 2 m / 1 m | own copy → own copy | City Open Data Policy | unclear | M | medium | Table Mountain front, Lion's Head, Twelve Apostles, Chapman's Peak… |

<details><summary>69 sources of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| Cabo Verde, Fogo, Cha das Caldeiras (Santa Catarina do Fogo) (`cv-cf`) | – / 0.25 m | index+files | CC BY 4.0 (Zenodo record) | low |
| Spain, Ceuta (`es-ce`) | 5 m / 5 m | WCS | CC BY 4.0 (scne.es) | low |
| Spain, Melilla (`es-ml`) | 5 m / 5 m | WCS | CC BY 4.0 (scne.es) | low |
| Rwanda (`rw`) | 10 m / – | index+files | CC BY 4.0 | low |
| Sudan, Nile valley dam sites (`sd-nile`) | – / – | on-request | none published | low |
| South Africa, eThekwini (Durban): digital twin phase 0; metro lidar 2016 unpublished (`za-kzn`) | 0.1 m / 0.1 m | ImageServer | none found | low |
| South Africa, Kruger National Park (Mpumalanga and Limpopo), research DEM (`za-mp`) | 0.25 m / 0.25 m | index+files | CC BY 4.0 | low |
| Angola (`ao`) | – / – | – | – | none |
| Burkina Faso (`bf`) | – / – | – | – | none |
| Burundi (`bi`) | – / – | none | – | none |
| Benin (`bj`) | – / – | – | – | none |
| Botswana (`bw`) | – / – | none | – | none |
| DR Congo (`cd`) | – / – | – | – | none |
| Central African Republic (`cf`) | – / – | – | – | none |
| Republic of the Congo (`cg`) | – / – | – | – | none |
| Cote d'Ivoire (`ci`) | – / – | – | – | none |
| Cameroon (`cm`) | – / – | – | – | none |
| Djibouti (`dj`) | – / – | none | none published | none |
| Algeria (`dz`) | – / – | none | none published | none |
| Egypt (`eg`) | – / – | none | none published | none |
| Western Sahara (`eh`) | – / – | none | none published | none |
| Eritrea (`er`) | – / – | none | none published | none |
| Ethiopia (`et`) | – / – | none | – | none |
| Gabon (`ga`) | – / – | – | – | none |
| Ghana (`gh`) | – / – | – | – | none |
| The Gambia (`gm`) | – / – | – | – | none |
| Guinea (`gn`) | – / – | – | – | none |
| Equatorial Guinea (`gq`) | – / – | – | – | none |
| Guinea-Bissau (`gw`) | – / – | – | – | none |
| Kenya (`ke`) | – / – | none | – | none |
| Comoros (`km`) | – / – | none | – | none |
| Liberia (`lr`) | – / – | – | – | none |
| Lesotho (`ls`) | – / – | none | – | none |
| Libya (`ly`) | – / – | none | none published | none |
| Libya, Derna, Wadi Derna (`ly-dr`) | – / 5 m | none | none published | none |
| Morocco (`ma`) | – / – | none | none published | none |
| Morocco, Al Haouz villages (`ma-07-alhaouz`) | – / – | on-request | none published | none |
| Morocco, Haouz basin, Guemassa fault (SW of Marrakech) (`ma-07-guemassa`) | – / 0.5 m | index+files | CC BY 4.0 | none |
| Madagascar (`mg`) | – / – | none | – | none |
| Mali (`ml`) | – / – | none | none published | none |
| Mauritania (`mr`) | – / – | none | none published | none |
| Mauritania, Nouakchott coastline (`mr-nouakchott`) | – / – | on-request | none published | none |
| Mauritius (with Rodrigues) (`mu`) | – / – | none | – | none |
| Malawi (`mw`) | – / – | none | – | none |
| Mozambique (`mz`) | – / – | none | – | none |
| Namibia (`na`) | – / – | none | – | none |
| Niger (`ne`) | – / – | none | none published | none |
| Nigeria (`ng`) | – / – | – | – | none |
| Seychelles (`sc`) | – / – | none | – | none |
| Sudan (`sd`) | – / – | none | none published | none |
| Saint Helena, Ascension and Tristan da Cunha, Ascension (`sh-ac`) | – / – | – | – | none |
| Saint Helena, Ascension and Tristan da Cunha, Saint Helena (`sh-hl`) | – / – | – | – | none |
| Saint Helena, Ascension and Tristan da Cunha, Tristan da Cunha (`sh-ta`) | – / – | – | – | none |
| Sierra Leone (`sl`) | – / – | – | – | none |
| Senegal (`sn`) | – / – | – | – | none |
| Somalia (`so`) | – / – | none | – | none |
| South Sudan (`ss`) | – / – | none | none published | none |
| Sao Tome and Principe (`st`) | – / – | – | – | none |
| Eswatini (`sz`) | – / – | none | – | none |
| Chad (`td`) | – / – | none | none published | none |
| Chad, N'Djamena (`td-nd`) | – / – | on-request | none published | none |
| Togo (`tg`) | – / – | – | – | none |
| Tunisia (`tn`) | – / – | none | none published | none |
| Tunisia, Ghar El Melh - Kalaat Landalous (coast) (`tn-23`) | – / – | on-request | none published | none |
| Tanzania (with Zanzibar) (`tz`) | – / – | none | ZMI imagery CC BY 4.0; no DSM published | none |
| Uganda (`ug`) | – / – | none | – | none |
| South Africa (`za`) | 25 m / – | portal-manual | unclear | none |
| Zambia (`zm`) | – / – | none | – | none |
| Zimbabwe (`zw`) | – / – | none | – | none |

</details>

### World

Global models with a row of their own; the others are described in [Asia's notes](source-survey/asia.md#global-and-regional-models).

<details><summary>1 source of low priority or without open data</summary>

| Source | DTM / DSM | Access | Licence | Priority |
| --- | --- | --- | --- | --- |
| Global except Russia, China, Mongolia, Greenland, Antarctica; India offset on purpose, 60 S - 84 N (`gem15`) | 15 m / 15 m | index+files, vsicurl-COG, STAC | CC BY 4.0 | low |

</details>

## What to watch for when implementing
- **Half-pixel origins**: France's LiDAR HD (pixel centres on whole and half metres), Tasmania's 2 m DEM (origin off
  whole metres), Bolzano's 0.5 m coverages: `grid_origin`, as for Poland.
- **Heights**: ArcticDEM and Greenland are above the WGS84 ellipsoid (a geoid correction before gap filling);
  Espírito Santo and Liguria's 5 m DTM are whole metres; Mecklenburg-Vorpommern stores the sea as 0, not nodata;
  Corsica uses IGN78, not NGF-IGN69; Italy's regions name their vertical datum rarely.
- **Services**: Norway's WCS 2.0.1 fails where 1.0.0 works; the Caribbean Netherlands serve WCS 1.1.1; Saxony-Anhalt
  answers multipart; Wallonia's server and one English survey tile ignore HTTP Range (a test streamed 477 MB before
  it was stopped): read with a byte cap; Flanders' firewall refuses subsetting parameters; Czechia's ImageServer
  interpolates from a TIN of thinned points (compare with Copernicus first); Colombia's ImageServers serve the
  coarse raster unless the fine one is asked for.
- **Access**: Portugal and Sweden need a free account, Denmark and Finland a token, New Zealand's and Norway's
  orthophotos a key; Australia's ELVIS refuses our User-Agent (403) and its buckets are requester-pays (not worked
  around); Berlin, data.gov.il, data.go.th and gov.im refuse scripts.
- **Versions**: Austria publishes yearly editions of the whole country; Scotland, British Columbia, New Zealand's
  surveys and Canada's projects overlap and need composing per block (as `TnmBlocks`); Thuringia has two survey
  periods.
- **No surface model** in 23 of the 72 high and medium sources (Saxony-Anhalt, Sweden, Finland, Japan and most of
  its prefectures, Tasmania, Queensland, Cabo Verde...): lines over trees are not marked there, as in the USA.
- **No open orthophoto** for the UK, Canada, Australia (national) and parts of Italy: the map falls back to Esri or
  OpenStreetMap.
- **Second pass (2026-11-24)**:
  - Spain's WCS answers 0 with no nodata at Ceuta and Melilla: the surface model everywhere there, the terrain
    model on Moroccan land beyond a buffer of 1–3 km (Fnideq). `spain` stores both as heights of 0 m: false walls
    or water filling near the border are to be checked.
  - 2026-11-27: fixed: `spain` takes heights of exactly 0 m as no data and leaves its surface empty where MDS05
    holds only zeros ([Africa's notes](source-survey/africa.md#after-the-survey-spains-zeros-fixed-2026-11-27)).
  - Cabo Verde's DTM is whole metres, in EPSG:4826 with axes `M P`, its origin off whole metres and different per
    island (`grid_origin` per island); its orthophoto WMS fails, the 0.4 m pyramids answer as WCS coverages.
  - Yamanashi: the ground model is folder `03` (`01` and `02` are surface models), sheets clipped at the
    prefecture border. Hyogo and Kanagawa are text grids, Ehime's ZIPs Deflate64, the Forestry Agency's files
    partly one-row strips, Kochi's 40 000 × 30 000 px strips.
  - 2026-11-26: Hyogo is 172 GB (its folder `2022` holds `2021`'s sheets), Kyoto 39.55 GB in 12 ZIPs; Kanagawa's
    `.lem` codes −1111 and −9999 are no data, while Shimane's rows flagged −1111 carry heights; Tokushima's own
    files have a pixel of 0.49999987 m and corners 1–2 cm off the 0.5 m grid (read on their own pixels: the
    roadmap).
  - GEM-15 heights are on EGM96, with a shared no-data mask on walls (pixels more than 50 m off GLO-30 are voided);
    its terrain model cuts the tops of domes.
  - Argentina's sheets are `.img` and Zenodo's `/content` URLs do not end in `.tif`: our GDAL setting reads only
    `.tif`. NepalDTM's ZIPs read by `/vsizip//vsicurl/` would bypass `sources.net`. Rwanda's COG needs
    `GDAL_HTTP_VERSION=1.1`.
  - IGAC's services now sit on three host paths (`mapas/image`, `mapas2/image`, `mapas2/image2`); `mapas`
    answers on and off from abroad, `mapas2` not at all.
  - Georgia's WCS sits behind signed proxy URLs that expire after about 12 hours and a firewall that refuses
    scripts; Cape Town's elevation services serve pictures only (one height per GetFeatureInfo request).

## Open questions and requests
- **Terms to confirm**: Bulgaria (WCS with no fees stated, the orthophoto sold), Espírito Santo (no licence
  stated), Colombia (Resolución 616/2020, a scanned PDF), Sicily (none stated), Slovenia's newer survey, Iceland's
  2 m, Japan (does a site caching GSI tiles need an approval under Art. 30 of the Survey Act?), Queensland's
  share-alike (does it reach derived lines?), Croatia (a clause against publishing readable coordinates and heights).
- **Requests to agencies**: Geoscience Australia (automated access to ELVIS for a non-commercial site), LINZ (a
  developer key for the orthophoto), Croatia's DGU (the clause), Rio de Janeiro (the 2019 lidar as data), Bulgaria's
  ministry (terms and vertical datum).
- **Look again later**: Italy's national PST portal (in maintenance until 2026-11-06), Romania's geoportal (offline
  after a ransomware attack), Thuringia's download server, Quebec's server, Argentina's IGN (DNS), Greece's new
  lidar, Israel's GovMap 3D release, Scotland's national programme (to 2027), Otago in New Zealand (2026–28).

Added by the second pass (2026-11-24), one line each:
- **Terms to confirm**:
  - Cabo Verde: the WCS states no fees and no constraints, but no licence (automatic reads, caching, derived lines,
    the credit wording).
  - Cape Town: does the Open Data Policy ("freely used, shared and built-on by anyone, anywhere, for any purpose")
    cover the lidar, or is it a paid "spatial data service" (R384 per hour of labour)?
  - Georgia: "Use for commercial purposes is prohibited" in the record (read once, not confirmed), no licence
    document; redistribution not granted.
  - Argentina: do IGN's terms (free sharing, credit "FUENTE: Instituto Geográfico Nacional", the data's date) cover
    the 5 m sheets? Córdoba: IDECOR states no terms of its own.
  - Japan's prefectures: is a caching public site free of a Survey Act approval, as assumed for the built Tokyo and
    Shizuoka sources (Yamanashi is the same case)? Gifu's licence is unknown. 2026-11-26: the Act's Article 43
    makes a copy of a public survey's results put where the public can receive it subject to the planning body's
    approval; the built sources read on demand into the cache, and a hosted copy needs approvals, none asked by
    2026-11-28 ([Asia's notes](source-survey/asia.md#after-the-second-pass-what-the-builds-found-2026-11-26-to-2026-11-28)). Still open: whether the terrain the
    public site itself sends to browsers (the 3D view's terrain patches, the lines' height profiles) needs an
    approval; the builds go on and the question is to go into the requests to the providers (the user,
    2026-11-27); none is sent yet (2026-11-28).
  - Niterói (no licence found), Belo Horizonte (the Zenodo copy's README says "TODO: confirm terms of use"),
    Pernambuco PE3D (an account's terms), Bogotá and Medellín (CC BY 4.0 and CC BY-SA 4.0 per a third party only).
  - GEM-15 is "Experimental (under review)"; NepalDTM and the High Mountain Asia mosaic rest on NextView imagery
    whose sharing terms are unclear.
- **Requests to agencies**:
  - INGT, Cabo Verde (ingt@ingt.gov.cv): the terms, the model's year and method, a finer DTM or a DSM, a working
    orthophoto service.
  - City Maps, Cape Town (city.maps@capetown.gov.za): the 2025 1 m DTM and DSM or the 2 m DTM, the terms, the credit
    wording, the CRS and vertical datum.
  - eThekwini GIS: the 2016 metro lidar (Kloof Gorge, Monteseel). CD:NGI: any DEM finer than 25 m.
  - NAPR, Georgia: resolution, coverage, method, permission for automated reads and caching, a stable WCS URL, the
    lidar pilot. Armenia's Cadastre Committee: the "relief" layer and its WCS.
  - IGN Argentina (asesoriatecnica@ign.gob.ar): the 5 m sheets of Bariloche 1.1/1.2, Córdoba 7.4, Cuyo 6.1/6.2/6.7
    and Santa Cruz 2.3, the terms for a public site, format, CRS and vertical datum.
  - IGAC: the licence and the pixel size of the new services (Chicamocha). Niterói SMU / SIGeo: the licence of the
    2019 point clouds. IGC São Paulo: the 2023–24 lidar of the Serra da Mantiqueira and the Serra do Mar.
    Prodabel, Belo Horizonte: the terms of the lidar ground points. CIREN, Chile: the licence of the island ZIP (Isla
    de Pascua, Juan Fernández); the DGA: its glacier lidar DEMs.
  - Yamanashi: the credit wording (2026-11-26: built crediting the dataset's title and owner, as no document
    prescribes a wording). Hiroshima DoboX: access from abroad. Taiwan's dataset contact: foreign
    automated download of the 20 m ZIPs. BIG, Indonesia: DEMNAS terms and a download without a captcha. UP TCAGP:
    the final Taal licence.
  - Low value, for completeness: Sudan's DIU (the Nile lidar), Chad's MATUH (N'Djamena), Mali's IGM (any DEM from
    the SPOT-6 coverage: the one lead for Hombori and Bandiagara), Djibouti's CERD (the Asal rift, Goda), the
    St Helena GIS section, IGN Bénin, the author of the Tristan da Cunha DEMs.
- **For a person in a browser** (hosts that time out, refuse scripts or are geo-blocked from here):
  - Africa: data.gov.ma and ANCFCC (Morocco), CNCT (Tunisia), MASDAP (Malawi), the World Bank data catalogue (its
    API answered 429), GFDRR's "Open Cities Africa" final report (403).
  - South America: IGAC's `mapas2` host, Bogotá's IDECA, GeoMedellín, PE3D, SIGSC (Santa Catarina), Bahia's SEI,
    SIGTIERRAS (Ecuador), IGN Perú (certificate error), GeoBolivia, SEDUH (Distrito Federal), IGC São Paulo's WCS.
    Chile: SERNAGEOMIN's image server and the regional IDEs of Magallanes, Aysén, Araucanía, Valparaíso and
    Tarapacá.
  - Asia: Gifu's map portal, Hiroshima DoboX (geo-blocked), TGOS (Taiwan), V-World (South Korea), data.go.th,
    archive.data.gov.my, LiPAD's coverage service, KGIS Karnataka, Şeffaf Ankara, ALAMGaC's open data list
    (Mongolia), nsdi.gov.ge (Georgia: switch on the DEM layer and see its extent).
- **Look again later**: Argentina's IGN answers again (2026-11-24); the Forestry Agency's project of 2026 to unify
  the prefectures' lidar; Rio Grande do Sul's state lidar (2026–27) and Paraná's new survey; São Paulo's state lidar;
  IGAC's new services; Bénin's geoportal (geo.ign.bj); GEM-15 leaving its experimental status; Chile's proposed
  national lidar concession (MOP's private initiative IP 524 of 2026-06-22, stage "Presentación"; most likely not
  open data). Added 2026-11-28: the Forestry Agency's files that answered HTTP 500 (all of Higashimikawa's and
  Oita's, 14 of Yoshinokawa's 16; Aichi and Oita are held until they answer); the unification of FY2025 delivered
  the Agency's own areas only; the buckets `gic-osaka` and `gic-okayama` exist, and no catalogue record points at them yet.

## The data file
`source-survey/sources.json` is a JSON array, one object per source and line, as the agents wrote them plus:
`continent`, `group` (the research group), `public` (yes/no/unclear, from `public_site_ok`), and for high and medium
rows `index`, `read`, `licence_short` and `existing_class`. The agents' fields: `id` (ISO 3166-1, or 3166-2 for a
region), `country`, `region`, `agency`, `dtm` and `dsm` (`product`, `res_m`, `coverage`, `years`...), `access`,
`endpoint`, `format`, `crs`, `vertical`, `precision`, `alignment`, `versions`, `licence`, `licence_url`,
`attribution`, `auto_download`, `redistribution`, `commercial`, `public_site_ok`, `limits`, `ortho`, `tested`, `fit`,
`effort`, `highline`, `priority`, `risks`, `links`.

Rows of the second pass (2026-11-24) carry the group `r2-AFN`, `r2-AFW`, `r2-AFS` (Africa's three parts), `r2-SAM`
(South America), `r2-CHL` (Chile's dedicated pass), `r2-ASE`, `r2-ASW` (Asia's two parts) or `r2-AGG` (aggregators and regional models); the continent
`World` marks a global model. A row the second pass replaced keeps its old group, its first-pass tests (`tested`
holds both dates) and links, and any field the new row left empty. A priority qualified by the research ("after
the mail", "watch") is written as one of the four values, the qualifier at the front of `risks`. The two rows
added on 2026-11-28 (`jp-04`, `jp-17-kanazawa`) carry `r2-ASE`; what was learnt later is appended to a row's
fields as a dated clause, the earlier text kept.

## Links
All 662 links of the rows were requested on 2026-10-31 (HEAD, else GET): 558 answered, 29 certificate error, 25 no connection or timeout, 25 refused (401/403), 22 not found (404/410), 1 other (503), 1 other (400), 1 other (406). Government servers often refuse scripts or foreign networks, and the INSPIRE geoportal's certificate had expired, so only a 404 says much: these pages have moved or the address is wrong, and should be found again before they are used:

- <https://ancpi.ro/laki3/en>
- <https://basisdata.nl/hwh-ortho/Caribisch_NL/AUX/potree/index.html>
- <https://data.gov.il/api/3/action/package_search?fq=organization:israel_mapping_center&rows=100>
- <https://datacatalog.worldbank.org/search/dataset/0039936/caribbean-islands-digital-elevation-model>
- <https://datamap.gov.wales/layers/geonode:wg_lidar_2020_2022_delivery_index/metadata_detail>
- <https://dst.gov.in/sites/default/files/Final%20Approved%20Guidelines%20on%20Geospatial%20Data.pdf>
- <https://eurogeographics.org/?p=10319>
- <https://eurogeographics.org/?p=8777>
- <https://eurogeographics.org/app/uploads/2025/06/04.-Lolonis-P-et-al.-2025-Quality-control-procedures-for-high-definition-aerial-LIDAR-data-in-Greece-SDQ-2025-5th-Int-Work-on-SDQ-EuroSDR-Eurogeographics-Athens-Nov-20-21.pdf>
- <https://events.development.asia/system/files/materials/2024/11/202411-kazakhstan-national-center-geodesy-and-spatial-information_0.pdf>
- <https://github.com/resuly/property-scores/blob/main/docs/national-lidar-bake-handoff.md>
- <https://gsi.ie/en-ie/events-and-news/news/Pages/Open-Topographic-Data-Viewer.aspx>
- <https://lantmateriet.se/en/geodata/geodata-products/product-list/elevation-model-download>
- <https://mundialis.github.io/r.dem.import/r.dtm.import.hh.html>
- <https://owsproxy.lgl-bw.de/owsproxy/wcs/WCS_INSP_BW_Hoehe_Coverage_DGM1?REQUEST=GetCapabilities&SERVICE=WCS&version=2.0.1>
- <https://projects.europa.ba/Project/Details/C_2000026>
- <https://snig.dgterritorio.gov.pt/rndg/srv/api/records/0bcce93f-12e4-44ec-90b8-4fb42fe49b15>
- <https://snig.dgterritorio.gov.pt/rndg/srv/api/records/cb85978f-afa9-4b9a-b5ed-ae7628372e11>
- <https://www.gov.si/novice/2025-03-27-na-voljo-podatki-ciklicnega-laserskega-skeniranja-za-leti-2023-in-2024/>
- <https://www.gov.si/novice/2026-06-03-lidarski-podatki-za-celotno-slovenijo-dostopni-v-pregledovalniku-3d-podatkov/>
- <https://www.nrsc.gov.in/sites/default/files/pdf/ebooks/UIM-2024/12_UIM_2024.pdf>
- <https://www.sla.gov.sg/geospatial/2020/press-release-by-singapore-land-authority-launch-of-onemap3d-beta-at-singapore-geospatial-week-2020>

The second pass's links (2026-11-24) were not requested again in bulk.
