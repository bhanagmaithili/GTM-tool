/**
 * LinkedIn lead sheet -> Beacon CRM (Marketing Inbound).
 *
 * Each row becomes a Marketing Inbound prospect straight away (an MQL, unassigned,
 * no deal). To have rows wait for a lead approver instead, use
 * linkedin_leads_to_inbox.gs. Use one of the two on a sheet, not both.
 *
 * The CRM side needs LINKEDIN_LEADS_SECRET set (it refuses every row without it),
 * LINKEDIN_LEADS_ACTOR_EMAIL naming an active user the prospects are added as, and,
 * for the "new lead" email, LINKEDIN_LEADS_EMAIL_TO (empty sends none).
 *
 * Install: Extensions > Apps Script, paste this file, then in
 * Project Settings > Script Properties add:
 *   CRM_URL     e.g. https://gtm.beacon.li/api/v1/linkedin-leads
 *   CRM_SECRET  the shared secret (ask Maithili; never put it in the sheet)
 * Then run `install` once (authorise when asked).
 *
 * Only rows added AFTER `install` are sent. Each row gets a status in the
 * "CRM Status" column: sent / duplicate / failed: <reason>.
 * To resend a failed row, fix it and clear its CRM Status cell.
 */
var STATUS_HEADER = 'CRM Status';

function install() {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getSheets()[0];
  var statusCol = ensureStatusColumn_(sheet);
  var props = PropertiesService.getScriptProperties();
  // Everything already in the sheet is skipped; only later rows are sent.
  props.setProperty('START_ROW', String(sheet.getLastRow() + 1));
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'processNewRows') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('processNewRows').timeBased().everyMinutes(5).create();
  SpreadsheetApp.getUi().alert('Installed. Rows from row ' + props.getProperty('START_ROW') + ' onwards will be sent to the CRM every 5 minutes.');
}

function ensureStatusColumn_(sheet) {
  var lastCol = sheet.getLastColumn();
  var headers = sheet.getRange(1, 1, 1, lastCol).getValues()[0];
  var idx = headers.indexOf(STATUS_HEADER);
  if (idx >= 0) return idx + 1;
  sheet.getRange(1, lastCol + 1).setValue(STATUS_HEADER);
  return lastCol + 1;
}

function processNewRows() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) return;
  try {
    var props = PropertiesService.getScriptProperties();
    var url = props.getProperty('CRM_URL');
    var secret = props.getProperty('CRM_SECRET');
    var startRow = parseInt(props.getProperty('START_ROW') || '0', 10);
    if (!url || !secret || !startRow) return;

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
      if (String(row[statusCol - 1] || '').trim() !== '') continue;
      if (row.every(function (v) { return String(v).trim() === ''; })) continue;
      var rawDate = row[col('Date')];
      var payload = {
        'Date': rawDate instanceof Date ? Utilities.formatDate(rawDate, tz, 'yyyy-MM-dd') : String(rawDate || ''),
        'First Name': row[col('First Name')],
        'Last Name': row[col('Last Name')],
        'Email': row[col('Email')],
        'Company': row[col('Company')],
        'AI Summary': row[col('AI Summary')]
      };
      var cell = sheet.getRange(startRow + i, statusCol);
      try {
        var res = UrlFetchApp.fetch(url, {
          method: 'post',
          contentType: 'application/json',
          headers: { 'X-Beacon-Webhook-Secret': secret },
          payload: JSON.stringify(payload),
          muteHttpExceptions: true
        });
        var code = res.getResponseCode();
        var body = {};
        try { body = JSON.parse(res.getContentText()); } catch (e) {}
        if (code === 200 && body.status === 'created') cell.setValue('sent');
        else if (code === 200 && body.status === 'duplicate') cell.setValue('duplicate');
        else if (code === 200) cell.setValue('failed: ' + (body.reason || 'unknown'));
        else cell.setValue('failed: HTTP ' + code); // retried only if you clear the cell
      } catch (err) {
        cell.setValue('failed: ' + err);
      }
    }
  } finally {
    lock.releaseLock();
  }
}
