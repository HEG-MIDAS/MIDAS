// Author : David Nogueiras Blanco
// Last edition : 23.12.2026
// Project : MIDAS (HEG)

// CONSTANTS
const NBMAXPARALLELSEARCHS = 2;
const TYPESPLOTGRAPH = ['line', 'bar', 'scatter'];
// Limits of a data request (MIDAS_api/limits.py)
const MAXSTATIONS = 8;
const MAXPARAMETERS = 8;

// Global variables of the advanced view

// Arrays that will contain the elements selected by the user
// each dimension correspond to a research div used
var sources = [];
var stations = [];
var parameters = [];

// Will contain all the current indexes of the research interfaces
var arrayCurrentIdx = [];

// Data requests JSON object
var options = {};

// index to give to the next research interface created
var idxResearch = 1;

//////////////////////////////////////////////////////////////////////////////////////
// Define default dates of data research
//////////////////////////////////////////////////////////////////////////////////////

// Today, and 30 days ago at midnight
var dateEnd = new Date();
var dateStart = new Date();
dateStart.setDate(dateEnd.getDate() - 30);
dateStart.setHours(0, 0, 0, 0);

const pad2 = n => String(n).padStart(2, '0');

// Date -> value of a date field (local time)
function toDateValue(date) {
    return date.getFullYear() + '-' + pad2(date.getMonth() + 1) + '-' + pad2(date.getDate());
}

// Date -> value of a datetime-local field (local time)
function toInputValue(date) {
    return toDateValue(date) + 'T' + pad2(date.getHours()) + ':' + pad2(date.getMinutes());
}

// Value of a datetime-local field (local time) -> UTC ISO text sent to the server
function inputToUTC(value) {
    return new Date(value).toISOString();
}

// ADVANCED
document.getElementById("startingDate0").value = toInputValue(dateStart);
document.getElementById("endingDate0").value = toInputValue(dateEnd);
