"""The Apps Script a sheet runs to send its new rows to its feed. Generic: the CRM applies the feed's column map, so the script never changes per sheet.

The feed's URL is filled in; the key is never in the text (it goes in the script's properties by hand)."""
from __future__ import annotations

TEMPLATE = r"""/**
 * Beacon lead feed "__NAME__": sends new rows of THIS sheet to the Beacon CRM lead inbox.
 * The CRM maps your columns to lead fields (Marketing > Control panel > Lead feeds), so this script is the same for every sheet.
 * Setup (once): Extensions > Apps Script > paste this file > Project Settings > Script properties:
 *   KEY = the integration key (bk_...) for this feed. Keep it only here: never in the sheet or in this code.
 * Then run setup() once and authorise. After that every change to the sheet and a 5-minute timer call sendNewRows().
 * A row is sent when its 'CRM status' cell is empty. The result is written back: 'Sent', 'Duplicate', or 'Rejected: <why>' (fix the row, clear the cell to retry).
 * Nothing is deleted from the sheet. Leads wait in the CRM lead inbox until marketing accepts them; nothing is sent to anyone.
 */
var URL = '__URL__';
var STATUS = 'CRM status';
var MESSAGE = 'CRM message';
var BATCH = 100;

function setup() {
  if (!PropertiesService.getScriptProperties().getProperty('KEY')) throw new Error('Set the script property KEY first.');
  var sheet = SpreadsheetApp.getActiveSheet();
  var head = sheet.getRange(1, 1, 1, Math.max(1, sheet.getLastColumn())).getValues()[0].map(String);
  [STATUS, MESSAGE].forEach(function (h) { if (head.indexOf(h) < 0) { head.push(h); sheet.getRange(1, head.length).setValue(h); } });
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('sendNewRows').forSpreadsheet(SpreadsheetApp.getActive()).onChange().create();
  ScriptApp.newTrigger('sendNewRows').timeBased().everyMinutes(5).create();
}

function sendNewRows() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return;
  try {
    var key = PropertiesService.getScriptProperties().getProperty('KEY');
    var sheet = SpreadsheetApp.getActiveSheet();
    var last = sheet.getLastRow(), cols = sheet.getLastColumn();
    if (last < 2) return;
    var data = sheet.getRange(1, 1, last, cols).getValues();
    var head = data[0].map(String), sc = head.indexOf(STATUS), mc = head.indexOf(MESSAGE);
    if (sc < 0) return;
    var pending = [];
    for (var r = 1; r < data.length; r++) {
      if (String(data[r][sc]).trim() !== '') continue;
      var row = {};
      head.forEach(function (h, i) { var v = data[r][i]; if (h && h !== STATUS && h !== MESSAGE && v !== '' && v !== null) row[h] = (v instanceof Date) ? v.toISOString() : String(v).trim(); });
      if (Object.keys(row).length) pending.push({ rowIndex: r + 1, row: row });
    }
    for (var i = 0; i < pending.length; i += BATCH) {
      var chunk = pending.slice(i, i + BATCH);
      var res = UrlFetchApp.fetch(URL, { method: 'post', contentType: 'application/json', headers: { 'X-Beacon-Key': key },
        payload: JSON.stringify({ rows: chunk.map(function (c) { return c.row; }) }), muteHttpExceptions: true });
      var code = res.getResponseCode(), body = {};
      try { body = JSON.parse(res.getContentText()); } catch (e) {}
      var stamp = Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd HH:mm');
      if (code !== 200 && code !== 202) {
        chunk.forEach(function (c) { sheet.getRange(c.rowIndex, sc + 1).setValue('Failed: HTTP ' + code + ', clear this cell to retry'); if (mc >= 0) sheet.getRange(c.rowIndex, mc + 1).setValue(String(res.getContentText()).slice(0, 200)); });
        continue;
      }
      var bad = {};
      (body.errors || []).forEach(function (e) { bad[e.index] = e.message; });
      chunk.forEach(function (c, k) {
        var outcome = (body.results || [])[k];
        sheet.getRange(c.rowIndex, sc + 1).setValue(k in bad ? 'Rejected: ' + bad[k] : outcome === 'duplicate' ? 'Duplicate' : outcome === 'test' ? 'Sent (test)' : 'Sent');
        if (mc >= 0) sheet.getRange(c.rowIndex, mc + 1).setValue(stamp);
      });
    }
  } finally { lock.releaseLock(); }
}
"""


def render(name: str, url: str) -> str:
    return TEMPLATE.replace("__NAME__", name.replace("*/", "").replace("\n", " ")).replace("__URL__", url.replace("'", ""))
