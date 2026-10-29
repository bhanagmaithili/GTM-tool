/**
 * LinkedIn lead sheet -> Beacon CRM Lead inbox.
 *
 * Each new row is posted to the Lead inbox (POST /api/v2/intake/leads), where it
 * waits for a lead approver like any form lead: it gets the usual routing, the
 * duplicate check and the test-lead check, and is filed under the key's channel.
 * To add rows as prospects straight away instead, use linkedin_leads_to_crm.gs.
 * Use one of the two on a sheet, not both.
 *
 * Setup (an admin, once):
 *   1. In the CRM, Settings > Integrations > Inbound keys > New key.
 *      Name it "LinkedIn lead sheet" and pick the channel, e.g.
 *      LinkedIn Ads > Big Book Campaign (add the option under Settings >
 *      Fields & options > Marketing channels first if it isn't listed).
 *      Copy the key; it is shown once.
 *   2. In the sheet, Extensions > Apps Script, paste this file, then in
 *      Project Settings > Script Properties add:
 *        CRM_URL   https://<the CRM's address>/api/v2/intake/leads
 *        CRM_KEY   the key from step 1 (never put it in the sheet itself)
 *        FORM      optional, the campaign name shown on each lead
 *   3. Run `install` once and allow access when asked.
 *
 * Only rows added after `install` are sent, every 5 minutes. Each row gets a
 * "CRM Status": sent, test (from our own domain), duplicate, or failed: <why>.
 * A failed row is retried once you clear its CRM Status cell. If the CRM is
 * down or the key is wrong, rows are left blank and retried on the next run.
 */
var STATUS_HEADER = 'CRM Status';
var FIELDS = { first_name: 'First Name', last_name: 'Last Name', email: 'Email', company: 'Company', message: 'AI Summary' };

function install() {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  ensureStatusColumn_(sheet);
  var props = PropertiesService.getScriptProperties();
  props.setProperty('START_ROW', String(sheet.getLastRow() + 1));
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'processNewRows') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('processNewRows').timeBased().everyMinutes(5).create();
  SpreadsheetApp.getUi().alert('Installed. Rows from row ' + props.getProperty('START_ROW') + ' on are sent to the CRM Lead inbox every 5 minutes.');
}

function ensureStatusColumn_(sheet) {
  var lastCol = sheet.getLastColumn();
  var headers = sheet.getRange(1, 1, 1, lastCol).getValues()[0];
  var idx = headers.indexOf(STATUS_HEADER);
  if (idx >= 0) return idx + 1;
  sheet.getRange(1, lastCol + 1).setValue(STATUS_HEADER);
  return lastCol + 1;
}

function text_(value, tz) {
  if (value instanceof Date) return Utilities.formatDate(value, tz, 'yyyy-MM-dd');
  return String(value == null ? '' : value).trim();
}

/** The lead as the inbox takes it. external_id makes a resend of the same row count once. */
function lead_(row, col, tz, form) {
  var lead = {};
  Object.keys(FIELDS).forEach(function (field) {
    var i = col(FIELDS[field]);
    var value = i >= 0 ? text_(row[i], tz) : '';
    if (value) lead[field] = field === 'message' ? value.slice(0, 4000) : value;
  });
  var date = col('Date') >= 0 ? text_(row[col('Date')], tz) : '';
  var who = (lead.email || [lead.first_name, lead.last_name, lead.company].join(' ')).toLowerCase();
  lead.external_id = ('linkedin-sheet:' + who + ':' + date).slice(0, 200);
  if (form) lead.form = form;
  if (date) lead.submitted_on = date;
  return lead;
}

/** sent / test / duplicate / failed: <why>, or null to leave the row for the next run. */
function send_(url, key, lead) {
  var res = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: { 'X-Beacon-Key': key },
    payload: JSON.stringify(lead),
    muteHttpExceptions: true,
  });
  var code = res.getResponseCode();
  var body = {};
  try { body = JSON.parse(res.getContentText()); } catch (e) {}
  if (code === 202) {
    if (body.errors && body.errors.length) return 'failed: ' + body.errors[0].message;
    if (body.tests) return 'test';
    if (body.duplicates) return 'duplicate';
    return 'sent';
  }
  if (code === 401 || code === 403 || code === 429 || code >= 500) {
    console.warn('CRM answered HTTP ' + code + '; rows stay blank and are retried next run.');
    return null;
  }
  return 'failed: HTTP ' + code;
}

function processNewRows() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return;
  try {
    var props = PropertiesService.getScriptProperties();
    var url = props.getProperty('CRM_URL');
    var key = props.getProperty('CRM_KEY');
    var form = props.getProperty('FORM') || 'LinkedIn lead form';
    var startRow = parseInt(props.getProperty('START_ROW') || '0', 10);
    if (!url || !key || !startRow) return;

    var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
    var lastRow = sheet.getLastRow();
    if (lastRow < startRow) return;
    var statusCol = ensureStatusColumn_(sheet);
    var headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
    var col = function (name) { return headers.indexOf(name); };
    var values = sheet.getRange(startRow, 1, lastRow - startRow + 1, headers.length).getValues();
    var tz = SpreadsheetApp.getActiveSpreadsheet().getSpreadsheetTimeZone();

    for (var i = 0; i < values.length; i++) {
      var row = values[i];
      if (text_(row[statusCol - 1], tz) !== '') continue;
      if (row.every(function (v) { return text_(v, tz) === ''; })) continue;
      var status;
      try {
        status = send_(url, key, lead_(row, col, tz, form));
      } catch (err) {
        console.warn('Could not reach the CRM: ' + err);
        return; // network trouble: retry everything left on the next run
      }
      if (status === null) return;
      sheet.getRange(startRow + i, statusCol).setValue(status);
    }
  } finally {
    lock.releaseLock();
  }
}
