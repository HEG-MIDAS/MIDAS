// Author : David Nogueiras Blanco
// Last edition : 21.03.2024
// Project : MIDAS (HEG)

//////////////////////////////////////////////////////////////////////////////////////
// Elements Dashboard Selection
//////////////////////////////////////////////////////////////////////////////////////

// Selections of the filters that are complete: [{number, start, end, options}]
function completeFilters(){
    const filters = [];
    for (let cnt = 0; cnt < arrayCurrentIdx.length; cnt++) {
        const startValue = document.getElementById('startingDate'+arrayCurrentIdx[cnt].toString()).value;
        const endValue = document.getElementById('endingDate'+arrayCurrentIdx[cnt].toString()).value;
        // Dates filled and at least one source, station and parameter selected
        if (startValue != '' && endValue != '' && sources[cnt].length > 0 && stations[cnt].length > 0 && parameters[cnt].length > 0) {
            filters.push({
                number: cnt + 1,
                start: new Date(startValue),
                end: new Date(endValue),
                // dates are typed in local time and sent in UTC
                options: {'sources': sources[cnt], 'stations': stations[cnt], 'parameters': parameters[cnt],
                          'starting_date': inputToUTC(startValue), 'ending_date': inputToUTC(endValue)}
            });
        }
    }
    return filters;
}

// Draw (displayData) or download the data of the filters; the requests of the filters run in parallel
async function requestData(displayData = true){
    showDashboardError(null);
    const filters = completeFilters();
    if (filters.length == 0) {
        return;
    }
    // Loader icon
    const loader = document.getElementById('loader');
    const main = document.getElementById('mainAdvanced');
    loader.classList.add(myChart == null ? "loader" : "loader-with-main");
    main.classList.add("opacity-low");

    const label = filter => filters.length > 1 ? 'Filtre ' + filter.number + ' : ' : '';
    let errors = [];
    if (displayData) {
        const results = await Promise.all(filters.map(filter => requestDataFetch(filter.options)));
        errors = results.map((result, i) => result.error ? label(filters[i]) + result.error : null).filter(Boolean);
        if (errors.length == 0) {
            main.classList.remove("d-none");
            drawChart(filters.map((filter, i) => ({...filter, data: results[i].data})), 'mainAdvanced');
        }
    }
    else {
        // Hourly values, computed by the server (the chart may show daily values)
        const messages = await Promise.all(filters.map(filter =>
            downloadDataFetch(filter.options, 'gexplore_filtre' + filter.number + '.csv')));
        errors = messages.map((message, i) => message ? label(filters[i]) + message : null).filter(Boolean);
    }
    loader.className = '';
    main.classList.remove("opacity-low");
    if (errors.length > 0) {
        showDashboardError(errors.join(' — '));
    }
}

// Modify the properties of the accordeon component to be always open or not in function of the dedicated box
function fixedAccordeon(e){
    var data_to_pass = null;
    fixed = true;
    if (!e.checked) {
        data_to_pass = document.getElementById('accordionDashboard');
        fixed = false;
    }

    // Iterate over each accordion component to remove or not the property that closes it
    for (var i = 0; i < document.getElementsByClassName('accordion-collapse').length; i++) {
        document.getElementsByClassName('accordion-collapse')[i].dataset.bsParent = false;
        if (!fixed) {
            // Redifine bsParent if not fixed
            document.getElementsByClassName('accordion-collapse')[i].dataset.bsParent = '#accordionDashboard';
        }
        // Catch exemption launched the first time that config parent is setted and do redifine it always after
        try {
            bootstrap.Collapse.getInstance(document.getElementsByClassName('accordion-collapse')[i])._config.parent = data_to_pass;
        }
        catch {}
    }
}

// Function lauched when a source is selected or deselected by the user
// Adds or deletes the sources from the global array dedicated and enable the selection of stations
// if there is at least one source selected
async function select_source(e, idx){
    var index = arrayCurrentIdx.indexOf(idx);
    var stationsAccordeon = document.getElementById('headingStations'+idx.toString()).getElementsByTagName('button')[0];
    // Check if the user selected or deselected a source
    if (e.checked) {
        // If the user selects a source
        // Enable accordeon component for stations
        stationsAccordeon.disabled = false;
        // Add source to source array
        sources[index].push(e.value);
        // Prepare json body to POST request
        options = {'sources': sources[index]};
        requestStations(options, idx);
        var cs = document.getElementById('buttonStations'+idx.toString());
        // Open next accordeon if it is closed
        if (cs.getAttribute('aria-expanded') === 'false') {
            cs.click();
        }
    }
    else {
        // Deletes source from source array
        var idx_sources = sources[index].indexOf(e.value);
        if (idx_sources !== -1) {
            sources[index].splice(idx_sources, 1);
        }
        // If there is no sources selected
        if (sources[index].length == 0) {
            // Closes all open accordeons below
            var cs = document.getElementById('buttonStations'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
            cs = document.getElementById('buttonParameters'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
            cs = document.getElementById('buttonDates'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
            // Clear stations and parameters arrays
            stations[index] = [];
            parameters[index] = [];
            // Disable the possibility to expand accordeon of stations and parameters
            stationsAccordeon.disabled = true;
            var parametersAccordeon = document.getElementById('headingParameters'+idx.toString()).getElementsByTagName('button')[0];
            parametersAccordeon.disabled = true;
            parametersAccordeon = document.getElementById('headingDates'+idx.toString()).getElementsByTagName('button')[0];
            parametersAccordeon.disabled = true;

            handleSubmitButton();
        }
        else{
            // Prepare json body to POST request for the sources left
            options = {'sources': sources[index]};
            await requestStations(options, idx);
            if (!fixed) {
                // Open accordeon of stations
                var cs = document.getElementById('buttonStations'+idx.toString());
                cs.click();
            }
        }
        if (parameters[index].length == 0) {
            var cs = document.getElementById('buttonDates'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
        }
    }
}

// Function lauched when a station is selected or deselected by the user
// Adds or deletes the stations from the global array dedicated and enable the selection of parameters
// if there is at least one station selected
function select_station(e, idx){
    var index = arrayCurrentIdx.indexOf(idx);
    var parametersAccordeon = document.getElementById('headingParameters'+idx.toString()).getElementsByTagName('button')[0];
    // Split the value to an array of elements (value of e is formed as => value="source station")
    var array_e_values = e.value.split(' ');
    // Check if the user selected or deselected a station
    if (e.checked) {
        // Add station value to its dedicated array
        stations[index].push(array_e_values.at(-1));
        // Prerare json body for POST request
        options = {'sources': sources[index], 'stations': stations[index]};
        // If the user selects a stations
        // Enable accordeon component for parmeters
        parametersAccordeon.disabled = false;
        requestParameters(options, idx)
        // Open parameters accordion if it's closed
        var cs = document.getElementById('buttonParameters'+idx.toString());
        if (cs.getAttribute('aria-expanded') === 'false') {
            cs.click();
        }
    }
    else {
        // Deletes station from its array
        var idx_stations = stations[index].indexOf(array_e_values.at(-1));
        if (idx_stations !== -1) {
            stations[index].splice(idx_stations, 1);
        }
        if (stations[index].length == 0) {
            // If there is no more stations in the array, closes all accordeons below
            var cs = document.getElementById('buttonParameters'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
            var cs = document.getElementById('buttonDates'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
            // Set parameters array to empty
            parameters[index] = [];
            // Disabled accordeons below
            parametersAccordeon.disabled = true;
            var datesAccordeon = document.getElementById('headingDates'+idx.toString()).getElementsByTagName('button')[0];
            datesAccordeon.disabled = true;

            handleSubmitButton();
        }
        else{
            // Prepare json body to POST request for the stations left
            options = {'sources': sources[index], 'stations': stations[index]};
            requestParameters(options, idx)
            // Open next accordeon if the accordeons are not fixed
            if (!fixed) {
                var cs = document.getElementById('buttonParameters'+idx.toString());
                cs.click();
            }
        }
    }
}

// Function lauched when a parameter is selected or deselected by the user
// Adds or deletes the parameters from the global array dedicated and enable the selection of dates
// if there is at least one parameter selected
function select_parameter(e, idx){
    var index = arrayCurrentIdx.indexOf(idx);
    var datesAccordeon = document.getElementById('headingDates'+idx.toString()).getElementsByTagName('button')[0];
    // Split the value to an array of elements (value of e is formed as => value="source station1,station2 parameter")
    var array_e_values = e.value.split(' ');
    // Check if the user selected or deselected a parameter
    if (e.checked) {
        parameters[index].push(array_e_values.at(-1));
        // If the user selects a parameter
        // Enable accordeon component for dates
        datesAccordeon.disabled = false;
        // Open dates accordeon if it is closed
        var cs = document.getElementById('buttonDates'+idx.toString());
        if (cs.getAttribute('aria-expanded') === 'false') {
            cs.click();
        }
        handleSubmitButton();
    }
    else {
        // Delete parameter from its array
        var idx_param = parameters[index].indexOf(array_e_values.at(-1));
        if (idx_param !== -1) {
            parameters[index].splice(idx_param, 1);
        }
        if (parameters[index].length == 0) {
            // If there are no paremeters left in the dedicated array
            // Closes and disable date accordeon
            var cs = document.getElementById('buttonDates'+idx.toString());
            if (cs.getAttribute('aria-expanded') === 'true') {
                cs.click();
            }
            datesAccordeon.disabled = true;
            handleSubmitButton();
        }
        else{
            // Open next accordeon if the accordeons are not fixed
            if (!fixed) {
                var cs = document.getElementById('buttonDates'+idx.toString());
                cs.click();
            }
        }
    }
}
