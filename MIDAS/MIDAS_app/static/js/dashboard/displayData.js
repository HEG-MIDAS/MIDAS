// Author : David Nogueiras Blanco
// Last edition : 23.12.2026
// Project : MIDAS (HEG)

//////////////////////////////////////////////////////////////////////////////////////
// Echarts
//////////////////////////////////////////////////////////////////////////////////////

// Charts of the page: mainID ("mainAdvanced", "mainMap") -> {chart, option}
const charts = {};

// Colors of the series (validated categorical palette: light / dark steps of the same hues)
const SERIES_COLORS = {
    clair: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'],
    sombre: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'],
};

function currentTheme() {
    return window.gxTheme ? window.gxTheme() : 'clair';
}

// Text, axes and grid colors of the theme (CSS variables of gexplore.css)
function chartInk() {
    const css = getComputedStyle(document.documentElement);
    const value = (name, fallback) => (css.getPropertyValue(name) || '').trim() || fallback;
    return {
        text: value('--color-base-content', '#1b2733'),
        muted: value('--gx-muted', '#5b6672'),
        grid: value('--gx-line', '#e3e8ee'),
        axis: value('--gx-border-strong', '#d3dbe3'),
        surface: value('--color-base-100', '#ffffff'),
        primary: value('--color-primary', '#0b6e8a'),
    };
}

// Colors of the theme applied to an option (axes, legend, tooltip, zoom slider)
function themeOption(option) {
    const ink = chartInk();
    const axisColors = axis => Object.assign(axis, {
        nameTextStyle: { color: ink.muted },
        axisLabel: Object.assign(axis.axisLabel || {}, { color: ink.muted }),
        axisLine: Object.assign(axis.axisLine || {}, { lineStyle: { color: ink.axis } }),
        splitLine: { lineStyle: { color: ink.grid } },
    });
    option.color = SERIES_COLORS[currentTheme()];
    option.backgroundColor = 'transparent';
    option.textStyle = { fontFamily: 'Inter Variable, Inter, system-ui, sans-serif', color: ink.text };
    option.legend.textStyle = { color: ink.text };
    option.legend.pageTextStyle = { color: ink.muted };
    option.tooltip.backgroundColor = ink.surface;
    option.tooltip.borderColor = ink.axis;
    option.tooltip.textStyle = { color: ink.text };
    option.toolbox.iconStyle = { borderColor: ink.muted };
    option.xAxis.forEach(axisColors);
    option.yAxis.forEach(axisColors);
    option.dataZoom[1].textStyle = { color: ink.muted };
    option.dataZoom[1].borderColor = ink.axis;
    option.dataZoom[1].fillerColor = ink.primary + '26';
    option.dataZoom[1].handleStyle = { color: ink.surface, borderColor: ink.primary };
    option.dataZoom[1].moveHandleStyle = { color: ink.primary };
    return option;
}

// Legend of the echarts plot: on a wide plot it stays on the left of the toolbox (right padding),
// on a narrow one (phone) it goes on its own line under the toolbox
function isNarrowChart(mainID) {
    const element = document.getElementById(mainID);
    return element != null && element.clientWidth > 0 && element.clientWidth < 700;
}

function echartsLegend(mainID, legendData) {
    if (isNarrowChart(mainID)) {
        return { type: 'scroll', data: legendData, top: 28, left: 0, right: 0, padding: [0, 0, 0, 0] };
    }
    return { type: 'scroll', data: legendData, padding: [0, 400, 400, 0] };
}

// Top of the plot area: under the legend line on a narrow plot, echarts default (60) otherwise
function echartsGridTop(mainID) {
    return isNarrowChart(mainID) ? 85 : 60;
}

// Apply the changes made to the option of a chart (statistics, type of display, limits of the axes)
function refreshChart(mainID) {
    const state = charts[mainID];
    if (state) {
        state.chart.setOption(state.option, true);
    }
}

// Create (or create again, with the colors of the theme) the echarts instance of a chart
function initChart(mainID) {
    const state = charts[mainID];
    if (state.chart) {
        state.chart.dispose();
    }
    state.chart = echarts.init(document.getElementById(mainID), currentTheme() == 'sombre' ? 'dark' : null);
    state.chart.setOption(themeOption(state.option), true);
}

// Theme changed (site.js): charts drawn again with the new colors
document.addEventListener('gx-theme', function () {
    Object.keys(charts).forEach(initChart);
});

// On resize: only resize the charts (they used to be destroyed and drawn again at every resize event)
let resizeTimer = null;
window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
        Object.keys(charts).forEach(function (mainID) {
            const state = charts[mainID];
            if (document.getElementById(mainID).clientWidth == 0) {
                return;  // hidden view or closed dialog: resized when shown again
            }
            const legend = echartsLegend(mainID, state.option.legend.data);
            if (legend.top !== state.option.legend.top) {
                legend.textStyle = state.option.legend.textStyle;
                legend.pageTextStyle = state.option.legend.pageTextStyle;
                state.option.legend = legend;
                state.option.grid.top = echartsGridTop(mainID) + (state.option.xAxis.length > 1 ? 25 : 0);
                state.chart.setOption({ legend: state.option.legend, grid: state.option.grid });
            }
            state.chart.resize();
        });
    }, 150);
});

// Loader over a chart while its data is requested
function setChartLoading(mainID, loading) {
    const loader = document.getElementById(mainID == 'mainMap' ? 'loaderMap' : 'loader');
    loader.hidden = !loading;
    document.getElementById(mainID).classList.toggle('opacity-low', loading);
}

// Draw lines on echarts plot following the requested parameter
function addMarkLineToEchartsPlot(mainID, checked, typeString, nameString){
    charts[mainID].option.series.forEach(function (serie) {
        const lines = serie.markLine.data.filter(line => line.type !== typeString);
        if (checked) {
            lines.push({ type: typeString, name: nameString });
        }
        serie.markLine.data = lines;
    });
    refreshChart(mainID);
}

// Line, bar or scatter for one series
function changeLinePlotDisplay(mainID, name, displayType){
    charts[mainID].option.series.forEach(function (serie) {
        if (serie.name == name) {
            serie.type = displayType;
        }
    });
    refreshChart(mainID);
}

// Change the extreme values displayed on a Y axis (empty field: automatic)
function changeXtremeValuesDisplayYAxis(mainID, value, axisIndex, changeMax=true){
    charts[mainID].option.yAxis[axisIndex][changeMax ? 'max' : 'min'] = value.length == 0 ? undefined : Number(value);
    refreshChart(mainID);
}

// Panel of display settings: statistics, type of display per series, limits per Y axis.
// Built with textContent and addEventListener: names with an apostrophe (L'Aire...) used to break the panel.
function addRuleOfEChartsParameters(mainID){
    const option = charts[mainID].option;
    const baseDiv = document.getElementById(mainID == "mainMap" ? "EchartsParametersMap" : "EchartsParameters");
    baseDiv.replaceChildren();

    const details = element("details", "group rounded-[10px] border border-edge");
    details.id = "EchartsViewParameters-" + mainID;
    const summary = element("summary", "flex cursor-pointer list-none items-center gap-2 px-3 py-2 text-sm font-semibold text-nav");
    const chevron = icon("chevron-down", 15);
    chevron.classList.add("transition-transform", "group-open:rotate-180");
    summary.append(element("span", "", "Paramètres d'affichage"), chevron);
    details.appendChild(summary);

    const body = element("div", "flex flex-col gap-4 border-t border-line px-3 py-3 text-sm");

    // Statistics drawn as horizontal lines on every series
    const divStats = element("div", "flex flex-wrap gap-x-5 gap-y-2");
    [['average', 'Avg', 'Moyenne'], ['median', 'Median', 'Médiane'],
     ['max', 'Max', 'Maximum'], ['min', 'Min', 'Minimum']].forEach(function ([type, name, label]) {
        const lab = element("label", "flex cursor-pointer items-center gap-2");
        const input = element("input", "checkbox checkbox-sm checkbox-primary");
        input.type = "checkbox";
        input.id = "Check-" + type + "-" + mainID;
        input.addEventListener("change", () => addMarkLineToEchartsPlot(mainID, input.checked, type, name));
        lab.append(input, element("span", "", label));
        divStats.appendChild(lab);
    });
    const stats = element("div", "flex flex-col gap-2");
    stats.append(element("p", "gx-label", "Afficher"), divStats);
    body.appendChild(stats);

    // Type of display of each series
    const divPlot = element("div", "flex flex-col gap-2");
    divPlot.id = "EchartsViewParametersPlot-" + mainID;
    divPlot.appendChild(element("p", "gx-label", "Type de tracé"));
    const list = element("div", "grid gap-2 sm:grid-cols-2");
    option.series.forEach(function (serie) {
        const row = element("label", "flex min-w-0 items-center gap-2");
        const select = element("select", "select select-sm w-28 flex-none");
        select.setAttribute("aria-label", "Affichage de " + serie.name);
        TYPESPLOTGRAPH.forEach(function (type) {
            const opt = element("option", "", type);
            opt.value = type;
            select.appendChild(opt);
        });
        select.addEventListener("change", () => changeLinePlotDisplay(mainID, serie.name, select.value));
        row.append(select, element("span", "min-w-0 truncate", serie.name));
        row.title = serie.name;
        list.appendChild(row);
    });
    divPlot.appendChild(list);
    body.appendChild(divPlot);

    // Limits of each Y axis (one axis per parameter, shared by the stations and filters)
    const divAxes = element("div", "flex flex-col gap-2");
    divAxes.appendChild(element("p", "gx-label", "Limites des axes"));
    option.yAxis.forEach(function (axis, axisIndex) {
        if (!axis.name) {
            return;
        }
        const row = element("div", "flex flex-wrap items-center gap-2");
        row.appendChild(element("span", "min-w-32 font-medium", axis.name));
        [['Min', false], ['Max', true]].forEach(function ([label, isMax]) {
            const group = element("label", "input input-sm w-36");
            group.appendChild(element("span", "text-muted", label));
            const input = element("input", "");
            input.type = "number";
            input.setAttribute("aria-label", label + " de l'axe " + axis.name);
            input.addEventListener("input", () => changeXtremeValuesDisplayYAxis(mainID, input.value, axisIndex, isMax));
            group.appendChild(input);
            row.appendChild(group);
        });
        divAxes.appendChild(row);
    });
    body.appendChild(divAxes);

    details.appendChild(body);
    baseDiv.appendChild(details);
}

// Points [[time in ms, value], ...] of a series of the server (MIDAS_api.data.dashboard_series):
// regular series {start, step, values} or irregular {times, values}; null values cut the line
function seriesPoints(serie) {
    const points = new Array(serie.values.length);
    for (let i = 0; i < serie.values.length; i++) {
        const seconds = serie.times === undefined ? serie.start + i * serie.step : serie.times[i];
        points[i] = [seconds * 1000, serie.values[i]];
    }
    return points;
}

// Message above the chart (daily values for long periods)
function setChartNote(mainID, text) {
    const note = document.getElementById("chart-note-" + mainID);
    note.querySelector('[data-gx-message]').textContent = text || '';
    note.hidden = !text;
}

// Temporary messages for the stations without data
function alertEmptyStations(names) {
    names.forEach(station => showToast("Aucune donnée trouvée pour la station : " + station));
}

// Draw the chart in the page.
// filters: [{number, start: Date, end: Date, data: response of /request-data-dashboard/}]
// Time axis (one per filter, in the local time of the visitor), one Y axis per parameter.
function drawChart(filters, mainID) {
    const several = filters.length > 1;
    const xAxis = [], yAxis = [], series = [], legend = [], empty = [];
    const axisOfParameter = {};
    let daily = false;
    filters.forEach(function (filter, f) {
        daily = daily || filter.data.daily;
        filter.data.empty.forEach(station => empty.push(station));
        xAxis.push({
            type: 'time',
            min: filter.start.getTime(),
            max: filter.end.getTime(),
            position: f == 0 ? 'bottom' : 'top',
            name: several ? 'Filtre ' + filter.number : '',
            nameLocation: 'middle',
            nameGap: 26,
            axisLine: { onZero: false },
        });
        filter.data.series.forEach(function (serie) {
            if (!(serie.parameter in axisOfParameter)) {
                const k = yAxis.length;
                axisOfParameter[serie.parameter] = k;
                yAxis.push({
                    type: 'value',
                    name: serie.parameter,
                    position: k == 0 ? 'left' : 'right',
                    offset: k > 1 ? (k - 1) * 70 : 0,
                    alignTicks: true,
                    axisLine: { show: true },
                    max: undefined,
                    min: undefined,
                });
            }
            let name = serie.parameter + " (" + serie.station + " - " + serie.source + ")";
            if (several) {
                name += " · filtre " + filter.number;
            }
            const points = seriesPoints(serie);
            legend.push(name);
            series.push({
                name: name,
                type: 'line',
                xAxisIndex: f,
                yAxisIndex: axisOfParameter[serie.parameter],
                data: points,
                // only the visible points are drawn, reduced to the width of the chart
                sampling: 'lttb',
                showSymbol: points.length < 200,
                symbolSize: 6,
                lineStyle: { width: 2 },
                connectNulls: false,
                markLine: { data: [] },
            });
        });
    });

    alertEmptyStations(empty);
    setChartNote(mainID, daily
        ? "Plus d'un an : une valeur par jour (UTC) — moyenne, somme pour _Tot et PLU, max/min pour _Max/_Min. " +
          "« Télécharger » donne les valeurs horaires."
        : null);

    const allX = xAxis.map((_, i) => i);
    const option = {
        tooltip: {
            trigger: 'axis',
            valueFormatter: value => value == null ? '–' : Number(value).toLocaleString('fr-CH', { maximumFractionDigits: 2 }),
        },
        toolbox: {
            feature: {
                dataZoom: { yAxisIndex: 'none', title: { zoom: 'Zoomer', back: 'Annuler le zoom' } },
                magicType: { show: true, type: ['line', 'bar'], title: { line: 'Courbes', bar: 'Barres' } },
                restore: { show: true, title: 'Rétablir' },
                saveAsImage: { show: true, title: "Enregistrer l'image" }
            },
            padding: [0, 0, 0, 0]
        },
        legend: echartsLegend(mainID, legend),
        grid: {
            containLabel: true,
            // room for the names of the time axes when there are two filters
            top: echartsGridTop(mainID) + (several ? 25 : 0),
            bottom: several ? 90 : 70,
        },
        xAxis: xAxis,
        yAxis: yAxis.length > 0 ? yAxis : [{ type: 'value' }],
        dataZoom: [
            { type: 'inside', xAxisIndex: allX },
            { type: 'slider', xAxisIndex: allX }
        ],
        series: series,
    };
    charts[mainID] = charts[mainID] || {};
    charts[mainID].option = option;
    initChart(mainID);
    addRuleOfEChartsParameters(mainID);
}
