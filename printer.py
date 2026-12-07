import os
import fitz
from PIL import Image

def print_pdf_from_memory(raw,copies):
    PRINTER_NAME = os.environ.get("PRINTER_NAME", "")
    if os.name!="nt": raise RuntimeError("Windows printer driver is required.")
    import win32print, win32ui, win32con, win32gui
    doc=fitz.open(stream=raw,filetype="pdf")
    printer=PRINTER_NAME or win32print.GetDefaultPrinter()
    # Use the Windows queue's saved printer preferences. Some HP V4 drivers reject
    # per-job DEVMODE duplex negotiation even when the queue is configured for simplex.
    # Do not abort before sending the document; the operator must set Printing
    # Preferences > Print on both sides = Off (one-sided) in Windows.
    hdc=win32gui.CreateDC("WINSPOOL",printer,None)
    dc=win32ui.CreateDCFromHandle(hdc)
    HORZRES,VERTRES=8,10
    try:
        dc.StartDoc("AMANATH Print Pro customer order")
        for _ in range(copies):
            for page in doc:
                # Use the installed queue's configured A4 orientation. PyCDC has no
                # ResetDC method; fit each PDF page proportionally into the printable area.
                pw,ph=dc.GetDeviceCaps(HORZRES),dc.GetDeviceCaps(VERTRES)
                dpi_x=max(72,dc.GetDeviceCaps(88)); dpi_y=max(72,dc.GetDeviceCaps(90))
                if pw<=0 or ph<=0: raise RuntimeError("Printer reports no printable area.")
                pix=page.get_pixmap(matrix=fitz.Matrix(dpi_x/72,dpi_y/72),alpha=False,colorspace=fitz.csRGB)
                im=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
                # Raster pixels match the printer DPI; one image pixel maps to one device pixel.
                im.thumbnail((pw,ph),Image.Resampling.LANCZOS)
                x=(pw-im.width)//2; y=(ph-im.height)//2
                dc.StartPage()
                from PIL import ImageWin
                ImageWin.Dib(im).draw(dc.GetHandleOutput(),(x,y,x+im.width,y+im.height))
                dc.EndPage()
        dc.EndDoc()
    finally:
        try:
            if dc: dc.DeleteDC()
        except Exception: pass
        doc.close()
