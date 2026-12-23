// Author : David Nogueiras Blanco
// Last edition : 23.12.2026
// Project : MIDAS (HEG)

// Map view: the stations of every source on an OpenStreetMap map (one color per source),
// the popup of a station, the selection panel ("Ma sélection"), the legend of the sources
// (a click hides or shows their stations), the search and the filter by parameter.

//////////////////////////////////////////////////////////////////////////////////////
// Sources
//////////////////////////////////////////////////////////////////////////////////////

// Sources of the map: those of the API, rendered by the index view (json_script "sources-data");
// fixed list if the call to the API failed on the server side
var sourcesMap = ["climacity", "sabra", "vhg", "meteosuisse", "agrometeo", "ofev", "alplakes"];
var sourceNames = {};
var sourcesData = document.getElementById('sources-data');
if (sourcesData) {
    var sourcesFromApi = JSON.parse(sourcesData.textContent);
    if (sourcesFromApi.length > 0) {
        sourcesMap = sourcesFromApi.map(source => source.slug);
    }
    sourcesFromApi.forEach(source => sourceNames[source.slug] = source.name);
}

// Who publishes the data of a source (popup of a station)
const SOURCE_LABELS = {
    climacity: 'Station de la Prairie, HEPIA',
    sabra: "Qualité de l'air, État de Genève",
    vhg: 'Veille hydrologique, OCEau',
    meteosuisse: 'Météo et climat, Confédération',
    agrometeo: 'Agrométéo, Agroscope',
    ofev: 'Hydrologie fédérale',
    alplakes: 'Modèle du Léman, Eawag',
};

// Class of the color of a source (gx-src-<slug> in gexplore.css)
function sourceClass(slug) {
    return 'gx-src-' + String(slug).replace(/[^a-z0-9_-]/gi, '');
}

function sourceColor(slug) {
    const value = getComputedStyle(document.documentElement).getPropertyValue('--' + sourceClass(slug)).trim();
    return value || '#64748b';
}

//////////////////////////////////////////////////////////////////////////////////////
// State
//////////////////////////////////////////////////////////////////////////////////////

var allStations = [];          // [{slug, name, source, sourceName, lat, lng, exact}]
var stationBySlug = {};
var stationParameters = {};    // station slug -> [{slug, name, infos}]
var allParameters = [];        // [{slug, name, infos, stations: [slug]}]
var stationsMap = [];          // selected stations [{slug, name, source}]
var parametersMap = [];        // selected parameters [{slug, name}]
var hiddenSources = new Set();
var parameterFilter = new Set();
var markers = {};              // station slug -> {marker, halo, state}
var openedStation = null;      // station of the popup
var showAllParameters = false;
var mobileParametersOpen = false;
var mapPeriod = '30';

const collator = new Intl.Collator('fr', { sensitivity: 'base' });
const byName = (a, b) => collator.compare(a.name, b.name);

//////////////////////////////////////////////////////////////////////////////////////
// Map
//////////////////////////////////////////////////////////////////////////////////////

const GENEVA = [46.2026, 6.1235];
// Limits of the map: no zooming out past the Grand Genève region (zoom 10 ≈ 150 km wide on a computer,
// zoom 9 ≈ 80 km on a phone) and no panning away from the Geneva basin, from the Jura to the Alps
// foothills; setUpStationsOnMap widens the area if a station lies outside it.
const desktopQuery = window.matchMedia('(min-width: 768px)');
const minZoom = () => desktopQuery.matches ? 10 : 9;
const REGION = L.latLngBounds([45.70, 5.30], [46.75, 7.00]);
var map = L.map('map', {
    zoomControl: false,
    minZoom: minZoom(),
    maxBounds: REGION,
    maxBoundsViscosity: 1,
}).setView(GENEVA, 11);
desktopQuery.addEventListener('change', () => map.setMinZoom(minZoom()));

L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    // Politique OSM : les navigateurs doivent envoyer un Referer, sinon le trafic n'est pas attribuable
    // au site et OSM repond 403. Force l'envoi de l'origine quelle que soit la Referrer-Policy de la page.
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
}).addTo(map);

const isDesktop = () => desktopQuery.matches;

// Room taken by the panels over the map (desktop: column on the left; phone: search on top, sheet at the bottom)
function mapPadding() {
    if (isDesktop()) {
        return { topLeft: L.point(404, 80), bottomRight: L.point(80, 80) };
    }
    const sheet = document.getElementById('selection-panel').offsetHeight;
    return { topLeft: L.point(16, 120), bottomRight: L.point(16, sheet + 16) };
}

// Show every visible station
function fitStations() {
    const points = allStations.filter(stationVisible).map(station => [station.lat, station.lng]);
    if (points.length == 0) {
        map.setView(GENEVA, 11);
        return;
    }
    const padding = mapPadding();
    map.fitBounds(L.latLngBounds(points), { paddingTopLeft: padding.topLeft, paddingBottomRight: padding.bottomRight, maxZoom: 13 });
}

document.getElementById('zoomIn').addEventListener('click', () => map.zoomIn());
document.getElementById('zoomOut').addEventListener('click', () => map.zoomOut());
document.querySelectorAll('[data-gx-recenter]').forEach(button => button.addEventListener('click', fitStations));

// Phone: the Leaflet controls (attribution) stay above the selection sheet
if (window.ResizeObserver) {
    new ResizeObserver(function () {
        document.getElementById('midas-container-map').style.setProperty('--gx-sheet-h',
            document.getElementById('selection-panel').offsetHeight + 'px');
    }).observe(document.getElementById('selection-panel'));
}

//////////////////////////////////////////////////////////////////////////////////////
// Markers
//////////////////////////////////////////////////////////////////////////////////////

function isSelected(slug) {
    return stationsMap.some(station => station.slug === slug);
}

function stationHasFilteredParameter(station) {
    return (stationParameters[station.slug] || []).some(parameter => parameterFilter.has(parameter.slug));
}

function stationVisible(station) {
    return !hiddenSources.has(station.source) && (parameterFilter.size == 0 || stationHasFilteredParameter(station));
}

function markerIcon(station, highlighted) {
    const size = (highlighted ? 20 : 14) + (isDesktop() ? 0 : 2);
    return L.divIcon({
        className: 'gx-marker-icon' + (highlighted ? ' gx-marker-selected' : '') + (station.exact ? '' : ' gx-marker-approx'),
        html: '<span class="gx-marker ' + sourceClass(station.source) + '"></span>',
        iconSize: [size, size],
    });
}

function addMarker(station) {
    const marker = L.marker([station.lat, station.lng], {
        icon: markerIcon(station, false),
        title: station.name + ' — ' + station.sourceName + (station.exact ? '' : ' (position approximative)'),
        riseOnHover: true,
    });
    marker.on('click', () => openStation(station.slug));
    marker.on('add', function () {
        const node = marker.getElement();
        if (node) {
            node.setAttribute('role', 'button');
            node.setAttribute('aria-label', marker.options.title);
        }
    });
    // Coordinates known approximately: area of about 600 m around the point
    const halo = station.exact ? null : L.circle([station.lat, station.lng], {
        radius: 600, color: sourceColor(station.source), weight: 1, dashArray: '4 4', fillOpacity: 0.06, interactive: false,
    });
    markers[station.slug] = { marker: marker, halo: halo, state: '' };
}

// Show, hide or highlight the markers after a change (selection, popup, legend, filter)
function updateMarkers() {
    allStations.forEach(function (station) {
        const item = markers[station.slug];
        if (!stationVisible(station)) {
            item.marker.remove();
            if (item.halo) {
                item.halo.remove();
            }
            return;
        }
        if (item.halo && !map.hasLayer(item.halo)) {
            item.halo.addTo(map);
        }
        if (!map.hasLayer(item.marker)) {
            item.marker.addTo(map);
        }
        const highlighted = isSelected(station.slug) || openedStation === station.slug;
        const state = (highlighted ? 'on' : 'off') + (isDesktop() ? 'd' : 'm');
        if (item.state !== state) {
            item.marker.setIcon(markerIcon(station, highlighted));
            item.marker.setZIndexOffset(highlighted ? 1000 : 0);
            item.state = state;
        }
    });
    renderLegend();
}

window.matchMedia('(min-width: 768px)').addEventListener('change', updateMarkers);

//////////////////////////////////////////////////////////////////////////////////////
// Legend of the sources (desktop: bottom right; phone: chips under the search)
//////////////////////////////////////////////////////////////////////////////////////

var sourceOrder = [];

function renderLegend() {
    const counts = {};
    allStations.forEach(function (station) {
        if (parameterFilter.size == 0 || stationHasFilteredParameter(station)) {
            counts[station.source] = (counts[station.source] || 0) + 1;
        }
    });
    const desktop = document.getElementById('legend-sources');
    const mobile = document.getElementById('legend-mobile');
    desktop.replaceChildren();
    mobile.replaceChildren();
    sourceOrder.forEach(function (source) {
        const shown = !hiddenSources.has(source);
        [[desktop, 'gx-legend-item'], [mobile, 'gx-legend-chip']].forEach(function ([container, classes]) {
            const button = element('button', classes);
            button.type = 'button';
            button.setAttribute('aria-pressed', shown ? 'true' : 'false');
            button.title = (shown ? 'Masquer' : 'Afficher') + ' les stations ' + (sourceNames[source] || source);
            button.append(element('span', 'gx-source-dot ' + sourceClass(source)),
                          element('span', 'gx-legend-name', sourceNames[source] || source),
                          element('span', 'gx-legend-count', String(counts[source] || 0)));
            button.addEventListener('click', function () {
                if (hiddenSources.has(source)) {
                    hiddenSources.delete(source);
                } else {
                    hiddenSources.add(source);
                }
                if (openedStation && stationBySlug[openedStation].source === source) {
                    map.closePopup();
                }
                updateMarkers();
            });
            container.appendChild(button);
        });
    });
}

//////////////////////////////////////////////////////////////////////////////////////
// Filter by parameter (button next to the search)
//////////////////////////////////////////////////////////////////////////////////////

function renderParameterFilter() {
    const list = document.getElementById('parameterFilterList');
    list.replaceChildren();
    allParameters.forEach(function (parameter) {
        const label = element('label', 'flex cursor-pointer items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm hover:bg-base-200');
        const input = element('input', 'checkbox checkbox-sm checkbox-primary');
        input.type = 'checkbox';
        input.checked = parameterFilter.has(parameter.slug);
        input.addEventListener('change', function () {
            if (input.checked) {
                parameterFilter.add(parameter.slug);
            } else {
                parameterFilter.delete(parameter.slug);
            }
            parameterFilterChanged();
        });
        label.title = parameter.infos || '';
        label.append(input, element('span', 'min-w-0 flex-1 truncate', parameter.name),
                     element('span', 'text-xs text-muted tabular-nums', String(parameter.stations.length)));
        list.appendChild(label);
    });
    const count = document.getElementById('filterCount');
    count.textContent = String(parameterFilter.size);
    count.hidden = parameterFilter.size == 0;
    document.getElementById('parameterFilterClear').disabled = parameterFilter.size == 0;
}

function parameterFilterChanged() {
    if (openedStation && !stationVisible(stationBySlug[openedStation])) {
        map.closePopup();
    }
    renderParameterFilter();
    updateMarkers();
}

document.getElementById('parameterFilterClear').addEventListener('click', function () {
    parameterFilter.clear();
    parameterFilterChanged();
});

//////////////////////////////////////////////////////////////////////////////////////
// Popup of a station
//////////////////////////////////////////////////////////////////////////////////////

var stationPopup = L.popup({ className: 'gx-popup', closeButton: false, minWidth: 264, maxWidth: 264, offset: [0, -6] });

function popupContent(station) {
    const root = element('div', 'flex flex-col gap-2.5 p-3.5');

    const head = element('div', 'flex items-center gap-2');
    head.append(element('span', 'gx-src-badge ' + sourceClass(station.source), station.sourceName),
                element('span', 'min-w-0 flex-1 truncate text-xs font-medium text-muted', SOURCE_LABELS[station.source] || ''));
    const close = element('button', 'btn btn-ghost btn-square btn-xs -mr-1 text-muted');
    close.type = 'button';
    close.setAttribute('aria-label', 'Fermer');
    close.appendChild(icon('x', 15));
    close.addEventListener('click', () => map.closePopup());
    head.appendChild(close);

    const title = element('div');
    title.append(element('h3', 'text-[15.5px] leading-snug font-bold', station.name),
                 element('p', 'mt-0.5 text-[12.5px] text-muted', 'Données horaires' + (station.exact ? '' : ' · position approximative')));

    const parameters = stationParameters[station.slug] || [];
    const chips = element('div', 'flex flex-wrap gap-1.5');
    parameters.slice(0, 8).forEach(function (parameter) {
        const chip = element('span', 'rounded-md bg-base-200 px-2 py-[3px] text-xs text-nav', parameter.name);
        chip.title = parameter.infos || '';
        chips.appendChild(chip);
    });
    if (parameters.length > 8) {
        chips.appendChild(element('span', 'px-1 py-[3px] text-xs text-muted', '+' + (parameters.length - 8)));
    }
    if (parameters.length == 0) {
        chips.appendChild(element('span', 'text-xs text-muted', 'Aucun paramètre disponible'));
    }

    const selected = isSelected(station.slug);
    const toggle = element('button', selected ? 'gx-in-selection' : 'btn btn-primary btn-sm h-[38px] rounded-[10px]');
    toggle.type = 'button';
    toggle.setAttribute('aria-pressed', selected ? 'true' : 'false');
    toggle.append(icon(selected ? 'check' : 'plus', 16), element('span', '', selected ? 'Dans votre sélection' : 'Ajouter à la sélection'));
    toggle.title = selected ? 'Retirer de la sélection' : 'Ajouter cette station à la sélection';
    toggle.addEventListener('click', () => toggleStation(station.slug));

    root.append(head, title, chips, toggle);
    return root;
}

function openStation(slug) {
    const station = stationBySlug[slug];
    if (!station) {
        return;
    }
    openedStation = slug;
    const padding = mapPadding();
    stationPopup.options.autoPanPaddingTopLeft = padding.topLeft;
    stationPopup.options.autoPanPaddingBottomRight = padding.bottomRight;
    stationPopup.setLatLng([station.lat, station.lng]).setContent(popupContent(station)).openOn(map);
    updateMarkers();
}

function refreshPopup() {
    if (openedStation && map.hasLayer(stationPopup)) {
        stationPopup.setContent(popupContent(stationBySlug[openedStation]));
    }
}

map.on('popupclose', function () {
    openedStation = null;
    updateMarkers();
});

// Station of the search or of the selection panel: centered, popup opened
function goToStation(slug) {
    const station = stationBySlug[slug];
    if (!station) {
        return;
    }
    if (hiddenSources.has(station.source)) {
        hiddenSources.delete(station.source);
    }
    if (!stationVisible(station)) {
        parameterFilter.clear();
        renderParameterFilter();
    }
    updateMarkers();
    map.setView([station.lat, station.lng], Math.max(map.getZoom(), 13));
    openStation(slug);
}

//////////////////////////////////////////////////////////////////////////////////////
// Selection ("Ma sélection")
//////////////////////////////////////////////////////////////////////////////////////

// Parameters measured by at least one selected station
function availableParameters() {
    const found = {};
    stationsMap.forEach(function (station) {
        (stationParameters[station.slug] || []).forEach(parameter => found[parameter.slug] = parameter);
    });
    return Object.values(found).sort(byName);
}

function toggleStation(slug) {
    if (isSelected(slug)) {
        stationsMap = stationsMap.filter(station => station.slug !== slug);
    }
    else if (stationsMap.length >= MAXSTATIONS) {
        showToast('Une sélection compte ' + MAXSTATIONS + ' stations au plus.');
        return;
    }
    else {
        const station = stationBySlug[slug];
        stationsMap.push({ slug: slug, name: station.name, source: station.source });
    }
    selectionChanged();
}

function clearSelection() {
    stationsMap = [];
    parametersMap = [];
    selectionChanged();
}

function toggleParameter(parameter) {
    if (parametersMap.some(p => p.slug === parameter.slug)) {
        parametersMap = parametersMap.filter(p => p.slug !== parameter.slug);
    }
    else if (parametersMap.length >= MAXPARAMETERS) {
        showToast('Une sélection compte ' + MAXPARAMETERS + ' paramètres au plus.');
        return;
    }
    else {
        parametersMap.push({ slug: parameter.slug, name: parameter.name });
    }
    renderSelection();
}

function selectionChanged() {
    // Parameters of the stations removed from the selection are removed too
    const available = availableParameters();
    const slugs = new Set(available.map(parameter => parameter.slug));
    parametersMap = parametersMap.filter(parameter => slugs.has(parameter.slug));
    // A single parameter available: selected
    if (parametersMap.length == 0 && available.length == 1) {
        parametersMap.push({ slug: available[0].slug, name: available[0].name });
    }
    renderSelection();
    updateMarkers();
    refreshPopup();
}

function renderStations() {
    const list = document.getElementById('burger-map-stations');
    list.replaceChildren();
    stationsMap.forEach(function (station) {
        const item = element('div', 'gx-sel-item');
        const name = element('button', 'flex min-w-0 flex-1 cursor-pointer flex-col items-start text-left leading-tight');
        name.type = 'button';
        name.title = 'Voir ' + station.name + ' sur la carte';
        name.append(element('span', 'max-w-full truncate', station.name),
                    element('span', 'hidden text-xs font-normal text-muted md:block', sourceNames[station.source] || station.source));
        name.addEventListener('click', () => goToStation(station.slug));
        const remove = element('button', 'btn btn-ghost btn-square btn-xs text-muted md:btn-sm');
        remove.type = 'button';
        remove.setAttribute('aria-label', 'Retirer ' + station.name);
        remove.title = 'Retirer de la sélection';
        remove.appendChild(icon('x', 15));
        remove.addEventListener('click', () => toggleStation(station.slug));
        item.append(element('span', 'gx-source-dot ' + sourceClass(station.source)), name, remove);
        list.appendChild(item);
    });
}

function renderParameters() {
    const available = availableParameters();
    const chips = document.getElementById('burger-map-parameters');
    chips.replaceChildren();
    const selected = new Set(parametersMap.map(parameter => parameter.slug));
    // the selected parameters stay visible when the list is reduced
    const shown = showAllParameters ? available
        : available.filter((parameter, i) => i < 8 || selected.has(parameter.slug));
    shown.forEach(function (parameter) {
        const on = selected.has(parameter.slug);
        const chip = element('button', 'gx-chip');
        chip.type = 'button';
        chip.setAttribute('aria-pressed', on ? 'true' : 'false');
        chip.title = parameter.infos || parameter.name;
        if (on) {
            chip.appendChild(icon('check', 13));
        }
        chip.appendChild(element('span', '', parameter.name));
        chip.addEventListener('click', () => toggleParameter(parameter));
        chips.appendChild(chip);
    });
    if (available.length > shown.length || (showAllParameters && available.length > 8)) {
        const more = element('button', 'gx-chip gx-chip-more', showAllParameters ? 'Moins' : '+' + (available.length - shown.length) + ' autres');
        more.type = 'button';
        more.addEventListener('click', function () {
            showAllParameters = !showAllParameters;
            renderParameters();
        });
        chips.appendChild(more);
    }
    if (available.length == 0) {
        chips.appendChild(element('p', 'text-sm text-muted', 'Aucun paramètre pour ces stations.'));
    }
    // Phone: chips behind a button that sums up the selected parameters
    document.getElementById('parameters-summary').textContent = parametersMap.length > 0
        ? parametersMap.map(parameter => parameter.name).join(', ') : 'Choisir…';
    document.getElementById('parameters-toggle').setAttribute('aria-expanded', mobileParametersOpen ? 'true' : 'false');
    chips.classList.toggle('max-md:hidden', !mobileParametersOpen);
}

function renderSelection() {
    const count = stationsMap.length;
    const empty = count == 0;
    const badge = document.getElementById('selection-count');
    badge.hidden = empty;
    badge.querySelector('[data-gx-long]').textContent = count + (count > 1 ? ' stations' : ' station');
    badge.querySelector('[data-gx-short]').textContent = String(count);
    document.getElementById('selection-empty').hidden = !empty;
    document.getElementById('selection-details').hidden = empty;
    document.getElementById('selection-clear').hidden = empty;
    document.getElementById('selection-actions').classList.toggle('max-md:hidden', empty);
    renderStations();
    renderParameters();
    renderPeriod();
}

//////////////////////////////////////////////////////////////////////////////////////
// Period
//////////////////////////////////////////////////////////////////////////////////////

const startInput = document.getElementById('startingDateMap');
const endInput = document.getElementById('endingDateMap');

function setPeriod(period) {
    mapPeriod = period;
    if (period !== 'perso') {
        const end = new Date();
        const start = new Date();
        start.setDate(end.getDate() - Number(period));
        startInput.value = toDateValue(start);
        endInput.value = toDateValue(end);
    }
    renderPeriod();
}

// {start, end} of the period (local time; the end is now at the latest), null if it is not valid
function mapPeriodDates() {
    if (!startInput.value || !endInput.value) {
        return null;
    }
    const start = new Date(startInput.value + 'T00:00:00');
    let end = new Date(endInput.value + 'T23:59:59');
    const now = new Date();
    if (end > now) {
        end = now;
    }
    return start < end ? { start: start, end: end } : null;
}

function renderPeriod() {
    document.querySelectorAll('#period-seg [data-period]').forEach(button => {
        button.setAttribute('aria-pressed', button.dataset.period === mapPeriod ? 'true' : 'false');
    });
    // Phone: the dates are shown for a custom period only
    document.getElementById('card-map-temporality').classList.toggle('max-md:hidden', mapPeriod !== 'perso');
    const ready = stationsMap.length > 0 && parametersMap.length > 0 && mapPeriodDates() !== null;
    document.getElementById('displayButton').disabled = !ready;
    document.getElementById('csvButton').disabled = !ready;
}

document.querySelectorAll('#period-seg [data-period]').forEach(button => {
    button.addEventListener('click', () => setPeriod(button.dataset.period));
});
[startInput, endInput].forEach(input => input.addEventListener('input', function () {
    mapPeriod = 'perso';
    renderPeriod();
}));

//////////////////////////////////////////////////////////////////////////////////////
// Chart and CSV of the selection
//////////////////////////////////////////////////////////////////////////////////////

function mapRequestOptions(dates) {
    return {
        'sources': [...new Set(stationsMap.map(station => station.source))],
        'stations': stationsMap.map(station => station.slug),
        'parameters': parametersMap.map(parameter => parameter.slug),
        'starting_date': dates.start.toISOString(),
        'ending_date': dates.end.toISOString(),
    };
}

async function displayMapData() {
    const dates = mapPeriodDates();
    if (!dates || stationsMap.length == 0 || parametersMap.length == 0) {
        return;
    }
    const format = date => date.toLocaleDateString('fr-CH');
    document.getElementById('displayModalSummary').textContent =
        stationsMap.length + (stationsMap.length > 1 ? ' stations' : ' station') + ' · ' +
        parametersMap.length + (parametersMap.length > 1 ? ' paramètres' : ' paramètre') + ' · du ' +
        format(dates.start) + ' au ' + format(dates.end);
    document.getElementById('displayModal').showModal();
    showDashboardError(null, 'map');
    setChartLoading('mainMap', true);
    const result = await requestDataFetch(mapRequestOptions(dates));
    if (result.error) {
        showDashboardError(result.error, 'map');
    }
    else {
        drawChart([{ number: 1, start: dates.start, end: dates.end, data: result.data }], 'mainMap');
    }
    setChartLoading('mainMap', false);
}

async function downloadMapData() {
    const dates = mapPeriodDates();
    if (!dates) {
        return;
    }
    const button = document.getElementById('csvButton');
    button.disabled = true;
    const message = await downloadDataFetch(mapRequestOptions(dates), 'gexplore.csv');
    button.disabled = false;
    if (message) {
        showToast(message, 'error');
    }
}

document.getElementById('displayButton').addEventListener('click', displayMapData);
document.getElementById('csvButton').addEventListener('click', downloadMapData);
document.getElementById('selection-clear').addEventListener('click', clearSelection);
document.getElementById('parameters-toggle').addEventListener('click', function () {
    mobileParametersOpen = !mobileParametersOpen;
    renderParameters();
});
// Phone: the handle of the sheet folds or unfolds it
document.getElementById('sheet-handle').addEventListener('click', function () {
    const panel = document.getElementById('selection-panel');
    const folded = panel.classList.toggle('gx-sheet-folded');
    this.setAttribute('aria-expanded', folded ? 'false' : 'true');
});

//////////////////////////////////////////////////////////////////////////////////////
// Search: stations (name, close spelling) and parameters
//////////////////////////////////////////////////////////////////////////////////////

// Compute the levenshtein Distance between the given strings (used for the search)
const levenshteinDistance = (s, t) => {
    if (!s.length) return t.length;
    if (!t.length) return s.length;
    const arr = [];
    for (let i = 0; i <= t.length; i++) {
        arr[i] = [i];
        for (let j = 1; j <= s.length; j++) {
            arr[i][j] =
            i === 0
                ? j
                : Math.min(
                    arr[i - 1][j] + 1,
                    arr[i][j - 1] + 1,
                    arr[i - 1][j - 1] + (s[j - 1] === t[i - 1] ? 0 : 1)
                );
        }
    }
    return arr[t.length][s.length];
};

// Lower case, without accents
const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();

function searchMatches(text) {
    const query = normalize(text);
    const matches = name => normalize(name).includes(query) || (query.length >= 4 && levenshteinDistance(normalize(name), query) <= 2);
    const stationsFound = allStations.filter(station => matches(station.name) || station.slug.includes(query)).sort(byName).slice(0, 8);
    const parametersFound = allParameters.filter(parameter => normalize(parameter.name).includes(query)).slice(0, 5);
    return { stations: stationsFound, parameters: parametersFound };
}

const searchInput = document.getElementById('searchBar');
const resultsList = document.getElementById('cardResultsList');

function closeSearch() {
    resultsList.hidden = true;
    searchInput.setAttribute('aria-expanded', 'false');
}

function renderSearch() {
    const text = searchInput.value;
    resultsList.replaceChildren();
    if (normalize(text).length < 2) {
        if (text.length > 0) {
            resultsList.appendChild(element('li', 'px-3 py-2 text-sm text-muted', 'Entrez au moins 2 caractères'));
        }
        resultsList.hidden = text.length == 0;
        searchInput.setAttribute('aria-expanded', resultsList.hidden ? 'false' : 'true');
        return;
    }
    const found = searchMatches(text);
    const option = function (content, action) {
        const li = element('li');
        const button = element('button', 'flex w-full cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm hover:bg-base-200 focus:bg-base-200 focus:outline-none');
        button.type = 'button';
        button.setAttribute('role', 'option');
        button.append(...content);
        button.addEventListener('click', function () {
            closeSearch();
            searchInput.value = '';
            action();
        });
        li.appendChild(button);
        resultsList.appendChild(li);
    };
    if (found.stations.length > 0) {
        resultsList.appendChild(element('li', 'gx-label px-3 pt-2 pb-1', 'Stations'));
    }
    found.stations.forEach(station => option([
        element('span', 'gx-source-dot ' + sourceClass(station.source)),
        element('span', 'min-w-0 flex-1 truncate font-medium', station.name),
        element('span', 'text-xs text-muted', station.sourceName),
    ], () => goToStation(station.slug)));
    if (found.parameters.length > 0) {
        resultsList.appendChild(element('li', 'gx-label px-3 pt-2 pb-1', 'Paramètres'));
    }
    found.parameters.forEach(parameter => option([
        element('span', 'min-w-0 flex-1 truncate font-medium', parameter.name),
        element('span', 'text-xs text-muted', parameter.stations.length + (parameter.stations.length > 1 ? ' stations' : ' station')),
    ], function () {
        // only the stations that measure this parameter
        parameterFilter = new Set([parameter.slug]);
        parameterFilterChanged();
        fitStations();
    }));
    if (found.stations.length + found.parameters.length == 0) {
        resultsList.appendChild(element('li', 'px-3 py-2 text-sm text-muted', 'Aucun résultat'));
    }
    resultsList.hidden = false;
    searchInput.setAttribute('aria-expanded', 'true');
}

searchInput.addEventListener('input', renderSearch);
searchInput.addEventListener('focus', renderSearch);
searchInput.addEventListener('keydown', function (event) {
    const options = Array.from(resultsList.querySelectorAll('[role="option"]'));
    if (event.key === 'Enter' && options.length > 0) {
        event.preventDefault();
        options[0].click();
    }
    else if (event.key === 'ArrowDown' && options.length > 0) {
        event.preventDefault();
        options[0].focus();
    }
    else if (event.key === 'Escape') {
        closeSearch();
    }
});
resultsList.addEventListener('keydown', function (event) {
    const options = Array.from(resultsList.querySelectorAll('[role="option"]'));
    const index = options.indexOf(document.activeElement);
    if (event.key === 'ArrowDown' && index < options.length - 1) {
        event.preventDefault();
        options[index + 1].focus();
    }
    else if (event.key === 'ArrowUp') {
        event.preventDefault();
        (index > 0 ? options[index - 1] : searchInput).focus();
    }
    else if (event.key === 'Escape') {
        closeSearch();
        searchInput.focus();
    }
});
document.addEventListener('click', function (event) {
    if (!event.target.closest('#search-bar')) {
        closeSearch();
    }
});

//////////////////////////////////////////////////////////////////////////////////////
// Stations and parameters of every source, requested once
//////////////////////////////////////////////////////////////////////////////////////

async function setUpStationsOnMap() {
    try {
        const stationsData = await requestStationsSimplified({ 'sources': sourcesMap });
        allStations = stationsData
            .filter(station => station.latitude != null && station.longitude != null)
            .map(station => ({
                slug: station.slug, name: station.name,
                source: station.source.slug, sourceName: station.source.name,
                lat: parseFloat(station.latitude), lng: parseFloat(station.longitude),
                exact: station.coordinates_exact,
            }));
        allStations.forEach(station => stationBySlug[station.slug] = station);
        if (allStations.length > 0) {
            map.setMaxBounds(L.latLngBounds(REGION.getSouthWest(), REGION.getNorthEast())
                .extend(L.latLngBounds(allStations.map(station => [station.lat, station.lng])).pad(0.5)));
        }

        // Parameters of every station: popups, selection and filter without other requests
        const parametersData = await requestParametersSimplified({ 'sources': sourcesMap, 'stations': allStations.map(station => station.slug) });
        const parametersBySlug = {};
        parametersData.forEach(function (group) {
            const parameter = parametersBySlug[group.slug] ||
                (parametersBySlug[group.slug] = { slug: group.slug, name: group.name, infos: group.infos, stations: [] });
            group.station.split(',').forEach(function (slug) {
                if (stationBySlug[slug] && !parameter.stations.includes(slug)) {
                    parameter.stations.push(slug);
                    (stationParameters[slug] = stationParameters[slug] || []).push({ slug: group.slug, name: group.name, infos: group.infos });
                }
            });
        });
        allParameters = Object.values(parametersBySlug).filter(parameter => parameter.stations.length > 0).sort(byName);
        Object.values(stationParameters).forEach(list => list.sort(byName));

        // Sources from the one with the most stations
        const totals = {};
        allStations.forEach(station => totals[station.source] = (totals[station.source] || 0) + 1);
        sourceOrder = Object.keys(totals).sort((a, b) => totals[b] - totals[a] || collator.compare(a, b));
        allStations.forEach(station => sourceNames[station.source] = sourceNames[station.source] || station.sourceName);

        allStations.forEach(addMarker);
        updateMarkers();
        renderParameterFilter();
        fitStations();
    }
    catch (err) {
        console.log(err);
        showToast("Les stations n'ont pas pu être chargées : rechargez la page.", 'error');
    }
}

setPeriod('30');
renderSelection();
setUpStationsOnMap();
