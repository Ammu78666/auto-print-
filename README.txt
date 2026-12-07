AMANATH.ai — PRINT PRO V3
=========================

WINDOWS INSTALLATION (ONE COMMAND)
1. Download AMANATH_PRINT_PRO_V2.zip into Downloads (or place it at C:\).
2. Open Command Prompt and paste this ONE command:
   powershell -NoProfile -ExecutionPolicy Bypass -Command "$zip=Join-Path $env:USERPROFILE 'Downloads\AMANATH_PRINT_PRO_V2.zip'; if(!(Test-Path $zip)){$zip='C:\AMANATH_PRINT_PRO_V2.zip'}; if(!(Test-Path $zip)){$zip=(Get-ChildItem C:\ -Filter AMANATH_PRINT_PRO_V2.zip -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1).FullName}; if(!$zip){throw 'AMANATH_PRINT_PRO_V2.zip not found'}; $stage=Join-Path $env:TEMP ('AMANATH_'+[guid]::NewGuid()); Expand-Archive -LiteralPath $zip -DestinationPath $stage -Force; & (Join-Path $stage 'AMANATH_PRINT_PRO_V2\INSTALL_AND_START.cmd')"
   It locates the ZIP in Downloads or C:\, extracts to temporary staging, then runs the installer.
3. Existing project is backed up beside the target folder with a timestamp.
4. The installer creates .venv, installs requirements, prompts for a private admin PIN,
   generates APP_SECRET, and starts Flask bound only to 127.0.0.1.
5. Customer: http://127.0.0.1:8787
   Admin:    http://127.0.0.1:8787/admin
Press Ctrl+C in the server window to stop it.

CONFIGURATION
The installer creates a private .env with the requested shop name, UPI ID, printer name,
printer IP, price and limits. Keep .env private. Change settings there and restart.
Exact Windows printer name must match Settings > Printers & scanners. The configured IP is
informational only; this application prints through the installed Windows queue/driver.

EDITOR
- A4 portrait/landscape by default, 300-DPI canvas (2480x3508 portrait; 3508x2480 landscape).
  Customers do not need to enter dimensions in millimetres.
- Multi-image upload and phone camera capture, move, resize handles, aspect lock, rotate,
  zoom, fit/fill, crop, delete, text formatting, undo/redo and reset. Editor selection/crop guides
  and decorative page borders are excluded from exported print files.
- Existing PDF page count retained; each page is proportionally fitted and centered on A4.
- Browser canvas pixel dimensions correspond to 300 px/in; PDF page is 595.2756 x 841.8898 pt.
  The conversion is 72 PDF points/in and 25.4 mm/in.

ORDERS / PAYMENT
- Price defaults to ₹2 per page per copy; copies 1–10.
- UPI QR is generated for the order. Customer actions do not approve payment.
- Owner must verify actual UPI credit, then click Approve payment, then Print approved.
- Failed jobs remain in process RAM until retry or JOB_TTL_SECONDS expiry.

PRIVACY
- No customer document database or object storage. Document bytes and active order metadata
  remain in process memory and are cleared on restart, successful print, rejection or expiry.
- Upload cap defaults to 25 MB; PDF page cap 100; image dimensions capped at 10000 px.
- Logs do not include document contents. Avoid entering customer personal information.
- This is a local shop application, not hardened for direct public internet exposure. Do not
  publish port 8787 or expose it through a tunnel without HTTPS, an authenticated access layer,
  production WSGI server, firewall rules and operational review.
- The browser, Windows OS, Windows Print Spooler, installed driver, network and printer firmware
  may temporarily process or cache document data. Absolute zero-retention cannot be promised.

TROUBLESHOOTING
- Port 8787 in use: stop the older server with Ctrl+C and rerun installer.
- Python missing: install Python 3.12 64-bit with Python Launcher.
- Printer not listed: check Windows Settings > Printers & scanners and correct PRINTER_NAME in .env.
- Offline/driver errors: check printer power/network and Windows queue. Failed jobs stay available
  for retry until expiry; verify the queue before retrying to avoid duplicate output.
- Borderless printing depends on the printer hardware; the app does not draw a border and
  fits content proportionally inside the Windows driver's printable area.
- Blank or scaled output: confirm Windows printer paper is A4, scaling is 100% / actual size,
  and the driver printable area. Borderless margins are not guaranteed by the hardware.
- If a job expires or the app restarts, it is intentionally discarded.

TESTING NOTES
The included automated tests validate source syntax, A4 PDF geometry, image placement and
order/admin route behavior using Flask's test client. Actual HP printer output cannot be tested
outside the target Windows PC with the installed printer/driver.

V3 CUSTOMER EXPERIENCE
- Phone-friendly customer page with Camera and Add Photos actions.
- Multiple selected photos are automatically made into separate A4 pages by default.
- Optional collage mode arranges up to four photos on each A4 page.
- Simple touch crop editor supports dragging and pinch/slider zoom.
- Phone camera EXIF orientation is corrected before print preparation.
- Admin settings, .env credentials, UPI ID, shop name and printer configuration are retained by the installer.


V4 CUSTOMER UPDATES
- Mobile camera and gallery upload remain available.
- Separate-page mode places one photo on each A4 page.
- Arrange mode places up to four photos on each A4 page; drag each photo to move it and drag its corner handle to resize it.
- Each photo has an individual Crop control with touch drag and pinch zoom.
- A4 page previews are shown before payment/order submission.
- Windows printing now uses the saved Windows printer queue preferences instead of per-job DEVMODE duplex negotiation (which the HP PCL-6 V4 driver rejected). Before printing, open Settings > Printers & scanners > HP LaserJet > Printing preferences and set Print on both sides = Off / One-sided. The application then prints using that saved queue setting.


V4 SIMPLEX DRIVER COMPATIBILITY FIX
- Removed the per-job simplex DEVMODE negotiation that caused the HP PCL-6 V4 driver to reject every job.
- Printing uses the queue preferences. Set Windows Printing preferences to One-sided / Print on both sides Off before using the app.


RENDER (CLOUD) DEPLOYMENT
- Render runs Linux and cannot reach the shop printer. Render hosts the website (PRINT_MODE=agent);
  agent.py runs on the shop Windows PC, fetches paid jobs and prints them locally.
- Shop PC .env needs: SERVER_URL=https://<your-app>.onrender.com, AGENT_TOKEN=<from Render env>, PRINTER_NAME.
- Start the agent with:  python agent.py   (keep window open)
