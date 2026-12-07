"""Windows printing for the AMANATH print agent.

print_pdf_from_memory(raw, copies, sides="one", color="color") -> note (str)
  sides: "one" | "two"  (two = both sides, long-edge binding)
  color: "color" | "bw"
Returns a short note ("" when everything went as requested), e.g. when the printer
driver refused two-sided and the job was printed one-sided instead.
"""
import os
import fitz
from PIL import Image


def _duplex_devmode(printer):
    """Return a DEVMODE asking for two-sided printing, or raise if the driver can't do it."""
    import win32print, win32con
    ph = win32print.OpenPrinter(printer)
    try:
        port = win32print.GetPrinter(ph, 2).get("pPortName", "")
        try:  # DC_DUPLEX: 1 when the printer has a duplex unit
            if win32print.DeviceCapabilities(printer, port, win32con.DC_DUPLEX, None) != 1:
                raise RuntimeError("printer reports no duplex unit")
        except RuntimeError:
            raise
        except Exception:
            pass  # capability query unsupported by driver: try the DEVMODE anyway
        dm = win32print.DocumentProperties(0, ph, printer, None, None, 0)  # driver defaults
        dm.Duplex = win32con.DMDUP_VERTICAL                                  # long-edge flip
        dm.Fields |= win32con.DM_DUPLEX
        win32print.DocumentProperties(0, ph, printer, dm, dm, win32con.DM_IN_BUFFER | win32con.DM_OUT_BUFFER)
        if dm.Duplex != win32con.DMDUP_VERTICAL:
            raise RuntimeError("driver reset duplex setting")
        return dm
    finally:
        win32print.ClosePrinter(ph)


def print_pdf_from_memory(raw, copies, sides="one", color="color"):
    if os.name != "nt":
        raise RuntimeError("Windows printer driver is required.")
    import win32print, win32ui, win32gui
    from PIL import ImageWin

    printer = os.environ.get("PRINTER_NAME", "") or win32print.GetDefaultPrinter()
    note = ""
    hdc = None
    if sides == "two":
        try:
            hdc = win32gui.CreateDC("WINSPOOL", printer, _duplex_devmode(printer))
        except Exception as e:  # some V4 drivers reject per-job DEVMODE negotiation
            note = "Two-sided was refused by the printer driver (%s); printed one-sided." % str(e)[:80]
            hdc = None
    if hdc is None:
        # Plain queue preferences. Set Windows Printing Preferences to One-sided if one-sided is wanted.
        hdc = win32gui.CreateDC("WINSPOOL", printer, None)
    two_sided = sides == "two" and not note

    doc = fitz.open(stream=raw, filetype="pdf")
    dc = win32ui.CreateDCFromHandle(hdc)
    HORZRES, VERTRES = 8, 10
    started = False
    try:
        dc.StartDoc("AMANATH Print Pro customer order")
        started = True
        for c in range(copies):
            for page in doc:
                pw, ph = dc.GetDeviceCaps(HORZRES), dc.GetDeviceCaps(VERTRES)
                dpi_x, dpi_y = max(72, dc.GetDeviceCaps(88)), max(72, dc.GetDeviceCaps(90))
                if pw <= 0 or ph <= 0:
                    raise RuntimeError("Printer reports no printable area.")
                pix = page.get_pixmap(matrix=fitz.Matrix(dpi_x / 72, dpi_y / 72), alpha=False, colorspace=fitz.csRGB)
                im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                if color == "bw":
                    im = im.convert("L").convert("RGB")
                im.thumbnail((pw, ph), Image.Resampling.LANCZOS)
                x, y = (pw - im.width) // 2, (ph - im.height) // 2
                dc.StartPage()
                ImageWin.Dib(im).draw(dc.GetHandleOutput(), (x, y, x + im.width, y + im.height))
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
