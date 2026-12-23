// Author : David Nogueiras Blanco
// Last edition : 23.12.2026
// Project : MIDAS (HEG)

//////////////////////////////////////////////////////////////////////////////////////
// Fetch requests to get data Advanced part
//////////////////////////////////////////////////////////////////////////////////////

// Add CSRF into a constant to be used by the fetch requests
const csrf = document.querySelector('input[name="csrfmiddlewaretoken"]').value ;
// Request all the stations available for the selected sources
async function requestStations(options, idx){
    // Request station-dashboard view
    var index = arrayCurrentIdx.indexOf(idx);
    await fetch('/stations-dashboard/',{
        method: 'POST',
        headers: {
            'X-CSRFToken': csrf,
        },
        body: JSON.stringify(
            options
        )
    })
    .then(function(response) {
        // Handle json response
        return response.json();
    })
    .then(function(jsonData) {
        // Array that will contain all the slugs of the stations of the request
        var stationsSlug = [];
        var accordionStations = document.getElementById("accordionStations"+idx.toString());
        // Remove all the checkboxes of the stations in the element accordionStations
        while (accordionStations.firstChild) {
            accordionStations.removeChild(accordionStations.firstChild);
        }
        // Create checkboxes for the stations in the request
        for (var i = 0; i < jsonData.length; i++) {
            const id = "flexCheck" + jsonData[i]['slug'] + idx.toString();
            const label = element("label", "gx-check");
            label.setAttribute("for", id);
            const input = element("input", "checkbox checkbox-sm checkbox-primary");
            input.type = "checkbox";
            // Define the value of the input with the slug of the source concatenate with the station's slug
            input.value = jsonData[i]['source']['slug'].concat(" ", jsonData[i]['slug']);
            input.id = id;
            input.setAttribute('onclick', 'select_station(this, ' + idx.toString() + ')');
            label.append(input, element("span", "gx-source-dot " + "gx-src-" + jsonData[i]['source']['slug']),
                         element("span", "min-w-0 truncate", jsonData[i]['name']));
            label.title = jsonData[i]['name'] + " — " + jsonData[i]['source']['name'];
            accordionStations.appendChild(label);

            // Add slug of the station to our array that retrace all the station out of the request
            stationsSlug.push(jsonData[i]['slug'])
        }

        // This part check the boxes that were previously selected and can still be
        // Check if there is stations selected
        if (index != -1 && stations[index].length > 0){
            for (var i = stations[index].length-1; i >= 0; --i) {
                // Check if the station is still available to be selected
                if (stationsSlug.includes(stations[index][i])){
                    // Select the station box
                    document.getElementById("flexCheck"+stations[index][i]+idx.toString()).checked = true;
                    // Request for the parameters of the box selected and will do the same stuff
                }
                else {
                    // If the code enter here, it means that the station was not in the request so it is deleted from our stations' array 
                    stations[index].splice(i, 1);
                }
            }
            requestParameters({'sources': sources[index], 'stations': stations[index]}, idx)
        }
        // If there is no stations selected
        if (index == -1 || stations[index].length == 0) {
            var cs = document.getElementById('buttonParameters'+idx.toString());
            // Check if the parameters div is expanded
            if (cs.getAttribute('aria-expanded') === 'true') {
                // Closes it
                cs.click();
            }
            // Remove all parameters of the array
            parameters[index] = [];
            const parametersAccordeon = document.getElementById('headingParameters'+idx.toString()).getElementsByTagName('button')[0];
            // Disabled the accordeon of parameters as there is no stations selected
            parametersAccordeon.disabled = true;
        }
    });
}

// Request all the paremeters available for the selected stations and sources
function requestParameters(options, idx){
    var index = arrayCurrentIdx.indexOf(idx);
    // Request parameters to view parameters-dashboard
    fetch('/parameters-dashboard/',{
        method: 'POST',
        headers: {
            'X-CSRFToken': csrf,
        },
        body: JSON.stringify(
            options
        )
    })
    .then(function(response) {
        // Get a response on JSON format
        return response.json();
    })
    .then(function(jsonData) {
        // Array that will serve to know which parameters were in the request (we will use the slug)
        var parametersSlug = [];
        var accordionParameters = document.getElementById("accordionParameters"+idx.toString());
        // Delete all the checkboxes inside the parameter accordion
        while (accordionParameters.firstChild) {
            accordionParameters.removeChild(accordionParameters.firstChild);
        }
        // Create checkboxes for each parameter in the request
        for (var i = 0; i < jsonData.length; i++) {
            const id = "flexCheck" + jsonData[i]['slug'] + idx.toString();
            const label = element("label", "gx-check");
            label.setAttribute("for", id);
            const input = element("input", "checkbox checkbox-sm checkbox-primary");
            input.type = "checkbox";
            // Add value to parameter that contain the slugs of the source, station and parameter
            input.value = jsonData[i]['source'].concat(" ", jsonData[i]['station']).concat(" ", jsonData[i]['slug']);
            input.id = id;
            input.setAttribute('onclick', 'select_parameter(this, ' + idx.toString() + ')');
            label.append(input, element("span", "min-w-0 truncate", jsonData[i]['name']));
            // Information on the parameter: description, sources and stations that measure it
            const sourcesText = [...new Set(jsonData[i]['source'].split(","))].join(", ");
            const stationsText = [...new Set(jsonData[i]['station'].split(","))].join(", ");
            label.title = (jsonData[i]['infos'] ? jsonData[i]['infos'] + "\n" : "") +
                "Source(s) : " + sourcesText + "\nStation(s) : " + stationsText;
            if (jsonData[i]['infos']) {
                const info = icon("info", 14);
                info.classList.add("text-muted");
                label.appendChild(info);
            }
            accordionParameters.appendChild(label);

            // Add slug of the current paramter to our current parameter array
            parametersSlug.push(jsonData[i]['slug'])
        }

        // Check if there was paremeters selected
        if (parameters[index].length > 0){
            for (var i = parameters[index].length-1; i >= 0; --i) {
                // If the selected parameter is still in the request
                if (parametersSlug.includes(parameters[index][i])){
                    // Select it
                    document.getElementById("flexCheck"+parameters[index][i]+idx.toString()).checked = true;
                }
                else {
                    // If the selected parameter is not in the request, delete it from our list of selected parameters
                    parameters[index].splice(i, 1);
                }
            }
        }
        // After checking if there is still selected parameters, we check if there is none
        if (parameters[index].length == 0) {
            parameters[index] = [];
            var cs = document.getElementById('buttonDates'+idx.toString());
            // If the accordion containing the selection of dates is expanded
            if (cs.getAttribute('aria-expanded') === 'true') {
                // Closes it
                cs.click();
            }
        }

    });
}

// Error message of a failed dashboard request (400 invalid selection, 429 too many requests...)
async function responseError(response) {
    try {
        const body = await response.json();
        if (body && body.error) {
            return body.error;
        }
    } catch (error) {}
    return response.status == 429 ? 'Trop de requêtes : réessayez dans quelques secondes.' : 'Erreur du serveur (' + response.status + ')';
}

// Request data from the sources, stations, parameters, and date selected
// Returns {data} (format: MIDAS_api.data.dashboard_series) or {error: message}
async function requestDataFetch(options){
    try {
        const response = await fetch('/request-data-dashboard/', {
            method: 'POST',
            headers: {'X-CSRFToken': csrf},
            body: JSON.stringify(options)
        });
        if (!response.ok) {
            return {error: await responseError(response)};
        }
        return {data: await response.json()};
    } catch (error) {
        console.log(error);
        return {error: 'Le serveur ne répond pas : vérifiez votre connexion.'};
    }
}

// Download the hourly data of a selection as a CSV file. Returns an error message or null.
async function downloadDataFetch(options, fallbackName){
    try {
        const response = await fetch('/download-data-dashboard/', {
            method: 'POST',
            headers: {'X-CSRFToken': csrf},
            body: JSON.stringify(options)
        });
        if (!response.ok) {
            return await responseError(response);
        }
        const blob = await response.blob();
        const match = /filename="([^"]+)"/.exec(response.headers.get('Content-Disposition') || '');
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = match ? match[1] : fallbackName;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
        return null;
    } catch (error) {
        console.log(error);
        return 'Le serveur ne répond pas : vérifiez votre connexion.';
    }
}

//////////////////////////////////////////////////////////////////////////////////////
// Fetch requests to get data Map part
//////////////////////////////////////////////////////////////////////////////////////

// Request all the stations available for the selected sources in a simplified way
async function requestStationsSimplified(options){
    // Request station-dashboard view
    return fetch('/stations-dashboard/',{
        method: 'POST',
        headers: {
            'X-CSRFToken': csrf,
        },
        body: JSON.stringify(
            options
        )
    })
    .then(function(response) {
        // Handle json response
        return response.json();
    });
}

// Request all the paremeters available for the selected stations and sources
async function requestParametersSimplified(options){
    // Request parameters to view parameters-dashboard
    return fetch('/parameters-dashboard/',{
        method: 'POST',
        headers: {
            'X-CSRFToken': csrf,
        },
        body: JSON.stringify(
            options
        )
    })
    .then(function(response) {
        // Get a response on JSON format
        return response.json();
    });
}
