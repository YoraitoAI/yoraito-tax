/**
 * Yoraito Tax Google Sheets Add-on
 *
 * Installation:
 * 1. Open your Google Sheet
 * 2. Go to Extensions > Apps Script
 * 3. Paste this code
 * 4. Save and refresh the sheet
 * 5. Use menu: Yoraito Tax > Prepare Return
 *
 * Note: This add-on runs on Google's servers. For fully local processing,
 * export your sheet as xlsx and use the web app at http://localhost:17844
 */

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Yoraito Tax')
    .addItem('Prepare Return', 'runAction')
    .addItem('Check Server Status', 'checkServer')
    .addToUi();
}

function checkServer() {
  const ui = SpreadsheetApp.getUi();
  try {
    const response = UrlFetchApp.fetch('http://localhost:17844/api/health', {
      muteHttpExceptions: true
    });
    if (response.getResponseCode() === 200) {
      ui.alert('Server Status: Online\n\nYoraito Tax server is running on localhost:17844');
    } else {
      throw new Error('Server not responding');
    }
  } catch (e) {
    ui.alert('Server Status: Offline\n\nPlease start the server:\n  yoraito-tax-web\n\nOr use the web app directly at http://localhost:17844');
  }
}

function runAction() {
  const ui = SpreadsheetApp.getUi();
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const url = ss.getUrl();

  // Check server
  try {
    UrlFetchApp.fetch('http://localhost:17844/api/health', { muteHttpExceptions: true });
  } catch (e) {
    ui.alert('Server not running.\n\nPlease start: yoraito-tax-web\nThen try again.\n\nAlternatively, export your sheet as xlsx and use the web app directly.');
    return;
  }

  // Open the local web app with the sheet URL
  const webUrl = 'http://localhost:17844?sheet_url=' + encodeURIComponent(url);
  const html = HtmlService.createHtmlOutput(
    '<script>window.open("' + webUrl + '", "_blank");</script>' +
    '<p>Opening Yoraito Tax...</p>' +
    '<p>If nothing happens, visit: <a href="' + webUrl + '" target="_blank">' + webUrl + '</a></p>'
  );
  ui.showModalDialog(html, 'Opening Yoraito Tax...');
}
