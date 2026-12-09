"""Windows printing for the AMANATH print agent.

print_pdf_from_memory(raw, copies, sides="one", color="color") -> note (str)
  sides: "one" | "two"  (two = both sides, long-edge binding). Forced per job; if the driver
         refuses, the queue's saved setting is used, and one-sided on a two-sided queue is
         produced by leaving the back of each sheet blank.
  color: "color" | "bw"
Returns a short note ("" when everything went as requested), e.g. when the printer
driver refused two-sided and the job was printed one-sided instead.
"""
import os
import fitz
from PIL import Image


def _devmode(printer, duplex):
    """DEVMODE forcing duplex: 1 = one-sided, 2 = two-sided (long edge). Raises if the driver refuses."""
    import win32print, win32con
    ph = win32print.OpenPrinter(printer)
    try:
        if duplex > 1:
            port = win32print.GetPrinter(ph, 2).get("pPortName", "")
            try:  # DC_DUPLEX: 1 when the printer has a duplex unit
                if win32print.DeviceCapabilities(printer, port, win32con.DC_DUPLEX, None) != 1:
                    raise RuntimeError("printer reports no duplex unit")
            except RuntimeError:
                raise
            except Exception:
                pass  # capability query unsupported by driver: try the DEVMODE anyway
        dm = win32print.DocumentProperties(0, ph, printer, None, None, 0)  # driver defaults
        dm.Duplex = duplex
        dm.Fields |= win32con.DM_DUPLEX
        win32print.DocumentProperties(0, ph, printer, dm, dm, win32con.DM_IN_BUFFER | win32con.DM_OUT_BUFFER)
        if dm.Duplex != duplex:
            raise RuntimeError("driver reset the duplex setting")
        return dm
    finally:
        win32print.ClosePrinter(ph)


def _queue_duplex(printer):
    """The duplex mode saved in the Windows queue's Printing Preferences (1 one-sided, 2/3 two-sided) or None."""
    import win32print
    try:
        ph = win32print.OpenPrinter(printer)
        try:
            dm = win32print.GetPrinter(ph, 2).get("pDevMode")
            if dm is None:
                dm = win32print.DocumentProperties(0, ph, printer, None, None, 0)
            return int(dm.Duplex)
        finally:
            win32print.ClosePrinter(ph)
    except Exception:
        return None


def print_pdf_from_memory(raw, copies, sides="one", color="color", printer_name=""):
    if os.name != "nt":
        raise RuntimeError("Windows printer driver is required.")
    import win32print, win32ui, win32gui
    from PIL import ImageWin

    printer = printer_name or os.environ.get("PRINTER_NAME", "") or win32print.GetDefaultPrinter()   # per-job printer chosen in the admin panel
    note = ""
    blank_back = False      # simulate one-sided on a two-sided queue by leaving every back page blank
    two_sided = False
    want = 2 if sides == "two" else 1
    try:
        hdc = win32gui.CreateDC("WINSPOOL", printer, _devmode(printer, want))   # per-job setting honoured
        two_sided = want == 2
    except Exception as e:
        # Some HP V4 drivers refuse per-job DEVMODE. Fall back to the queue's saved preferences,
        # and make the result match what the customer chose whenever that is possible.
        hdc = win32gui.CreateDC("WINSPOOL", printer, None)
        qd = _queue_duplex(printer)
        queue_duplex = qd in (2, 3)
        if sides == "one":
            if queue_duplex:
                blank_back = True
                note = "Printer queue is set to two-sided; one-sided done by leaving the back of each sheet blank."
            elif qd != 1:
                note = "Could not confirm one-sided (%s); used printer defaults." % str(e)[:60]
        else:
            if queue_duplex:
                two_sided = True
            elif qd == 1:
                note = "Two-sided refused by the driver (%s); printed one-sided." % str(e)[:60]
            else:
                note = "Could not confirm two-sided (%s); used printer defaults." % str(e)[:60]

    doc = fitz.open(stream=raw, filetype="pdf")
    dc = win32ui.CreateDCFromHandle(hdc)
    HORZRES, VERTRES = 8, 10
    started = False
    try:
        dc.StartDoc("AMANATH Print Pro customer order")
        started = True
        cache = {}
        use_cache = copies > 1 and len(doc) <= 8   # render once, reuse for every copy (small jobs only: memory)

        def render(page):
            if use_cache and page.number in cache:
                return cache[page.number]
            # 300 dpi is plenty for A4 and 4x faster than rendering at 600 dpi; Windows scales it to the sheet
            rdpi = min(300 if len(doc) <= 10 else 240, max(72, dc.GetDeviceCaps(88)))   # big jobs: slightly lower dpi = much faster
            bw = color == "bw"
            # B&W is rendered straight to 8-bit grey: 3x less data to build and to spool than RGB
            pix = page.get_pixmap(matrix=fitz.Matrix(rdpi / 72, rdpi / 72), alpha=False, colorspace=fitz.csGRAY if bw else fitz.csRGB)
            im = Image.frombytes("L" if bw else "RGB", (pix.width, pix.height), pix.samples)
            if use_cache:
                cache[page.number] = im
            return im

        for c in range(copies):
            for page in doc:
                pw, ph = dc.GetDeviceCaps(HORZRES), dc.GetDeviceCaps(VERTRES)
                if pw <= 0 or ph <= 0:
                    raise RuntimeError("Printer reports no printable area.")
                im = render(page)
                k = min(pw / im.width, ph / im.height)          # fit inside the printable area
                dw, dh = int(im.width * k), int(im.height * k)
                x, y = (pw - dw) // 2, (ph - dh) // 2
                dc.StartPage()
                ImageWin.Dib(im).draw(dc.GetHandleOutput(), (x, y, x + dw, y + dh))
                dc.EndPage()
                if blank_back:
                    dc.StartPage()
                    dc.EndPage()
            # odd page count in duplex: blank back so the next copy starts on a fresh sheet
            if two_sided and len(doc) % 2 == 1 and c < copies - 1:
                dc.StartPage()
                dc.EndPage()
        dc.EndDoc()
        started = False
    except Exception:
        if started:
            try:
                dc.AbortDoc()  # don't leave a half-sent job stuck in the Windows queue
            except Exception:
                pass
        raise
    finally:
        try:
            dc.DeleteDC()
        except Exception:
            pass
        doc.close()
    return note
