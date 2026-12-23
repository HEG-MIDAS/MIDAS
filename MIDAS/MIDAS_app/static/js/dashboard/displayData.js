// Author : David Nogueiras Blanco
// Last edition : 23.12.2026
// Project : MIDAS (HEG)

//////////////////////////////////////////////////////////////////////////////////////
// Echarts
//////////////////////////////////////////////////////////////////////////////////////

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

// Apply the changes made to option (statistics, type of display, limits of the axes)
function refreshChart() {
    if (myChart) {
        myChart.setOption(option, true);
    }
}

// On resize: only resize the chart (it used to be destroyed and drawn again at every resize event)
let resizeTimer = null;
window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
        if (!myChart || !option.legend) {
            return;
        }
        const legend = echartsLegend(myChartMainID, option.legend.data);
        if (legend.top !== option.legend.top) {
            option.legend = legend;
            option.grid.top = echartsGridTop(myChartMainID);
            myChart.setOption({ legend: option.legend, grid: option.grid });
        }
        myChart.resize();
    }, 150);
});

// Draw lines on echarts plot following the requested parameter
function addMarkLineToEchartsPlot(checked, typeString, nameString){
    option.series.forEach(function (serie) {
        const lines = serie.markLine.data.filter(line => line.type !== typeString);
        if (checked) {
            lines.push({ type: typeString, name: nameString });
        }
        serie.markLine.data = lines;
    });
    refreshChart();
}

// Line, bar or scatter for one series
function changeLinePlotDisplay(name, displayType){
    option.series.forEach(function (serie) {
        if (serie.name == name) {
            serie.type = displayType;
        }
    });
    refreshChart();
}

// Change the extreme values displayed on a Y axis (empty field: automatic)
function changeXtremeValuesDisplayYAxis(value, axisIndex, changeMax=true){
    option.yAxis[axisIndex][changeMax ? 'max' : 'min'] = value.length == 0 ? undefined : Number(value);
    refreshChart();
}

// Small DOM helper
function element(tag, classes = [], text = null) {
    const node = document.createElement(tag);
    classes.forEach(c => node.classList.add(c));
    if (text !== null) {
        node.textContent = text;
    }
    return node;
}

// Panel of display settings: statistics, type of display per series, limits per Y axis.
// Built with textContent and addEventListener: names with an apostrophe (L'Aire...) used to break the panel.
function addRuleOfEChartsParameters(mainID){
    const baseDiv = document.getElementById(mainID == "mainMap" ? "EchartsParametersMap" : "EchartsParameters");
    baseDiv.replaceChildren();
    const collapseID = "collapseEchartsParameters-" + mainID;

    const div = element("div", ["container"]);
    div.id = "EchartsViewParameters-" + mainID;

    const title = element("div", ["echartsParametersCollapse", "echartsParametersCollapseOff"], "Paramètres d'affichage ");
    title.appendChild(element("i", ["fa-solid", "fa-chevron-down"]));
    title.dataset.bsToggle = "collapse";
    title.dataset.bsTarget = "#" + collapseID;
    title.setAttribute("role", "button");
    title.setAttribute("aria-expanded", "false");
    title.setAttribute("aria-controls", collapseID);
    div.appendChild(title);

    const divCollapse = element("div", ["collapse"]);
    divCollapse.id = collapseID;
    // Chevron turned when the panel opens or closes
    divCollapse.addEventListener("show.bs.collapse", () => title.classList.replace("echartsParametersCollapseOff", "echartsParametersCollapseOn"));
    divCollapse.addEventListener("hide.bs.collapse", () => title.classList.replace("echartsParametersCollapseOn", "echartsParametersCollapseOff"));

    // Statistics drawn as horizontal lines on every series
    const divStats = element("div", ["row"]);
    [['average', 'Avg', 'Afficher la moyenne'], ['median', 'Median', 'Afficher la médiane'],
     ['max', 'Max', 'Afficher le maximum'], ['min', 'Min', 'Afficher le minimum']].forEach(function ([type, name, label]) {
        const col = element("div", ["col"]);
        const input = element("input", ["form-check-input"]);
        input.type = "checkbox";
        input.id = "Check-" + type + "-" + mainID;
        input.addEventListener("change", () => addMarkLineToEchartsPlot(input.checked, type, name));
        const lab = element("label", ["form-check-label", "lab-param-echarts"], label);
        lab.setAttribute("for", input.id);
        col.append(input, lab);
        divStats.appendChild(col);
    });
    divCollapse.appendChild(divStats);
    divCollapse.appendChild(element("hr", ["solid"]));

    // Type of display of each series
    const divPlot = element("div");
    divPlot.id = "EchartsViewParametersPlot-" + mainID;
    option.series.forEach(function (serie) {
        const row = element("div", ["row"]);
        const colLabel = element("div", ["col-auto", "label-display-parameters"]);
        colLabel.appendChild(element("p", [], serie.name + " :"));
        const colSelect = element("div", ["col-auto"]);
        const select = element("select", ["form-select", "select-type-display"]);
        select.setAttribute("aria-label", "Affichage de " + serie.name);
        TYPESPLOTGRAPH.forEach(function (type) {
            const opt = element("option", [], type);
            opt.value = type;
            select.appendChild(opt);
        });
        select.addEventListener("change", () => changeLinePlotDisplay(serie.name, select.value));
        colSelect.appendChild(select);
        row.append(colLabel, colSelect);
        divPlot.appendChild(row);
    });
    divCollapse.appendChild(divPlot);
    divCollapse.appendChild(element("hr", ["dashed"]));

    // Limits of each Y axis (one axis per parameter, shared by the stations and filters)
    const divAxes = element("div");
    option.yAxis.forEach(function (axis, axisIndex) {
        const row = element("div", ["row"]);
        const colLabel = element("div", ["col-auto", "label-display-parameters"]);
        colLabel.appendChild(element("p", [], "Axe " + axis.name + " :"));
        row.appendChild(colLabel);
        [['Max', true], ['Min', false]].forEach(function ([label, isMax]) {
            const group = element("div", ["input-group", "mb-3", "col"]);
            group.appendChild(element("span", ["input-group-text"], label));
            const input = element("input", ["form-input", "form-control"]);
            input.type = "number";
            input.setAttribute("aria-label", label + " de l'axe " + axis.name);
            input.addEventListener("input", () => changeXtremeValuesDisplayYAxis(input.value, axisIndex, isMax));
            group.appendChild(input);
            row.appendChild(group);
        });
        divAxes.appendChild(row);
    });
    divCollapse.appendChild(divAxes);

    div.appendChild(divCollapse);
    baseDiv.appendChild(div);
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
    const id = "chart-note-" + mainID;
    let note = document.getElementById(id);
    if (!text) {
        if (note) {
            note.remove();
        }
        return;
    }
    if (!note) {
        note = element("div", ["alert", "alert-info", "text-center", "balise-infos"]);
        note.id = id;
        note.setAttribute("role", "status");
        const chart = document.getElementById(mainID);
        chart.parentElement.parentElement.insertBefore(note, chart.parentElement);
    }
    note.textContent = text;
}

// Temporary alert for the stations without data
function alertEmptyStations(names) {
    document.querySelectorAll(".divAlert").forEach(alert => alert.remove());
    names.forEach(function (station) {
        const divAlert = element("div", ["alert", "alert-warning", "alert-dismissible", "fade", "show", "divAlert"]);
        divAlert.setAttribute("role", "alert");
        const text = element("p", [], "Aucune donnée trouvée pour la station : ");
        text.appendChild(element("strong", [], station));
        const close = element("button", ["btn-close"]);
        close.type = "button";
        close.dataset.bsDismiss = "alert";
        close.setAttribute("aria-label", "Fermer");
        divAlert.append(text, close);
        document.body.appendChild(divAlert);
    });
    if (names.length > 0) {
        setTimeout(deleteSmoothlyAlertDiv, 2000);
    }
}

// Draw the chart in the page.
// filters: [{number, start: Date, end: Date, data: response of /request-data-dashboard/}]
// Time axis (one per filter, in the local time of the visitor), one Y axis per parameter.
function drawChart(filters, mainID) {
    myChartMainID = mainID;
    if (myChart) {
        myChart.dispose();
    }
    myChart = echarts.init(document.getElementById(mainID));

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
    option = {
        tooltip: {
            trigger: 'axis',
            valueFormatter: value => value == null ? '–' : Number(value).toLocaleString('fr-CH', { maximumFractionDigits: 2 }),
        },
        toolbox: {
            feature: {
                dataZoom: { yAxisIndex: 'none' },
                magicType: { show: true, type: ['line', 'bar'] },
                restore: { show: true },
                saveAsImage: { show: true }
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
    myChart.setOption(option, true);
    addRuleOfEChartsParameters(mainID);
}
