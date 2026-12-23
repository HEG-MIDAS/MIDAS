// Author : David Nogueiras Blanco
// Last edition : 23.12.2026
// Project : MIDAS (HEG)

//////////////////////////////////////////////////////////////////////////////////////
// Icons (Lucide, ISC licence), same drawings as the {% icon %} template tag
//////////////////////////////////////////////////////////////////////////////////////

const ICONS = {
    'x': '<path d="M18 6 6 18M6 6l12 12"/>',
    'check': '<path d="M20 6 9 17l-5-5"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'info': '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/>',
    'chevron-down': '<path d="m6 9 6 6 6-6"/>',
    'alert': '<path d="M10.3 3.9 2 18a2 2 0 0 0 1.7 3h16.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0ZM12 9v4M12 17h.01"/>',
};

// SVG element of an icon (decorative)
function icon(name, size = 16) {
    const span = document.createElement('span');
    span.className = 'inline-flex flex-none';
    span.setAttribute('aria-hidden', 'true');
    span.innerHTML = '<svg width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" focusable="false">' + ICONS[name] + '</svg>';
    return span;
}

// Small DOM helper: element(tag, "class names", text)
function element(tag, classes = '', text = null) {
    const node = document.createElement(tag);
    if (classes) {
        node.className = classes;
    }
    if (text !== null) {
        node.textContent = text;
    }
    return node;
}

//////////////////////////////////////////////////////////////////////////////////////
// Messages
//////////////////////////////////////////////////////////////////////////////////////

// Error message of the dashboard ('advanced' view or 'map' dialog); null hides it
function showDashboardError(message, view = 'advanced') {
    const element = document.getElementById(view == 'map' ? 'error-dashboard-message-map' : 'error-dashboard-message');
    element.querySelector('[data-gx-message]').textContent = message || '';
    element.hidden = !message;
}

// Temporary message at the bottom of the screen (kind: 'warning', 'info', 'error')
function showToast(text, kind = 'warning') {
    let toasts = document.getElementById('gx-toasts');
    if (!toasts) {
        toasts = element('div', 'toast toast-end toast-bottom z-[1500]');
        toasts.id = 'gx-toasts';
        toasts.setAttribute('aria-live', 'polite');
        document.body.appendChild(toasts);
    }
    const classes = {warning: 'alert-warning', info: 'alert-info', error: 'alert-error'};
    const alert = element('div', 'alert alert-soft max-w-sm whitespace-normal text-sm shadow-panel ' + (classes[kind] || ''));
    alert.setAttribute('role', 'status');
    alert.appendChild(icon(kind == 'info' ? 'info' : 'alert', 18));
    alert.appendChild(element('span', '', text));
    toasts.appendChild(alert);
    setTimeout(() => alert.remove(), 6000);
}

//////////////////////////////////////////////////////////////////////////////////////
// Map or advanced view (buttons [data-gx-view]); the advanced view is #avance in the address
//////////////////////////////////////////////////////////////////////////////////////

function setDashboardView(view) {
    const advanced = view == 'advanced';
    document.getElementById("midas-container-advanced").hidden = !advanced;
    document.getElementById("midas-container-map").hidden = advanced;
    document.querySelectorAll('[data-gx-view]').forEach(button => {
        button.setAttribute('aria-pressed', button.dataset.gxView == view ? 'true' : 'false');
    });
    if (history.replaceState) {
        history.replaceState(null, '', advanced ? '#avance' : location.pathname + location.search);
    }
    if (!advanced) {
        map.invalidateSize();
    }
    window.dispatchEvent(new Event('resize'));
}

document.addEventListener('click', function (event) {
    const button = event.target.closest('[data-gx-view]');
    if (button) {
        setDashboardView(button.dataset.gxView);
    }
});

//////////////////////////////////////////////////////////////////////////////////////
// Steps of a filter of the advanced view: button[data-gx-toggle] opens or closes its aria-controls
//////////////////////////////////////////////////////////////////////////////////////

document.addEventListener('click', function (event) {
    const button = event.target.closest('[data-gx-toggle]');
    if (!button || button.disabled) {
        return;
    }
    const open = button.getAttribute('aria-expanded') !== 'true';
    button.setAttribute('aria-expanded', open ? 'true' : 'false');
    document.getElementById(button.getAttribute('aria-controls')).hidden = !open;
});

//////////////////////////////////////////////////////////////////////////////////////
// Handle research and parallel research
//////////////////////////////////////////////////////////////////////////////////////

function filterCount() {
    return document.querySelectorAll("[id^='accordionDashboard']").length - 1;
}

function updateAddResearchButton() {
    const button = document.getElementById("addResearchButton");
    button.disabled = filterCount() >= NBMAXPARALLELSEARCHS;
    button.querySelector('[data-gx-count]').textContent = '(' + filterCount() + '/' + NBMAXPARALLELSEARCHS + ')';
}

// Titles "Filtre 1", "Filtre 2" following the order of the filters
function renumberFilters() {
    for (let i = 0; i < arrayCurrentIdx.length; i++) {
        document.querySelector("#title" + arrayCurrentIdx[i].toString()).textContent = "Filtre " + (i + 1);
    }
    // a single filter cannot be removed
    document.querySelectorAll("[id^='accordionDashboard'] .delete-search").forEach(button => {
        button.hidden = arrayCurrentIdx.length < 2;
    });
}

// Add research div for the advanced view
function addResearch(){
    // Check if it is possible to add a new research interface
    if (filterCount() < NBMAXPARALLELSEARCHS) {

        // Clone accordionDashboard0 that is used as reference and display the it
        var clone = document.getElementById("accordionDashboard0").cloneNode(true);
        clone.removeAttribute("hidden");

        // Modify the index of the element of the new accordion
        const index = idxResearch.toString();
        Array.from(clone.querySelectorAll("[id*='0']")).map(element => element.id = element.id.replace("0", index));
        clone.id = clone.id.replace("0", index);
        ["aria-controls", "aria-labelledby", "for", "onclick"].forEach(attribute => {
            Array.from(clone.querySelectorAll("[" + attribute + "*='0']")).map(element =>
                element.setAttribute(attribute, element.getAttribute(attribute).replace("0", index)));
        });

        // Add new index inside the array that will contain the current indexes
        arrayCurrentIdx.push(idxResearch);
        idxResearch++;

        // Create new arrays that will contain the data of the new research inside of the elements array
        sources.push([]);
        stations.push([]);
        parameters.push([]);

        var target = document.querySelector("#addResearchDiv");
        target.parentNode.insertBefore(clone, target);

        renumberFilters();
        handleSubmitButton();
    }
    updateAddResearchButton();
}

// First filter, shown when the page opens
addResearch();

// Activates or deactivates the submit button
// Check if required data is filled
function handleSubmitButton(){
    var domDates = document.querySelectorAll('*[id^="buttonDates"]');
    var wait4submit = false;
    domDates.forEach(function(element, currentIndex, listObj){
        if (element.disabled && currentIndex > 0){
            wait4submit = true;
        }
    })
    const disabled = wait4submit || domDates.length == 1;
    document.getElementById('submitButton').disabled = disabled;
    document.getElementById('downloadButton').disabled = disabled;
}

// Remove research div for the advanced view
function removeResearch(e, idx){
    e.closest("[id^='accordionDashboard']").remove();

    // Remove arrays with the data from the differents arrays of elements
    var index = arrayCurrentIdx.indexOf(idx);
    if (index !== -1) {
        arrayCurrentIdx.splice(index, 1);
        sources.splice(index, 1);
        stations.splice(index, 1);
        parameters.splice(index, 1);
    }
    handleSubmitButton();
    renumberFilters();
    updateAddResearchButton();
}
