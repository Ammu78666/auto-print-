"""Logic tests for printer.py using stand-ins for the Windows printing modules."""
import sys, types, unittest, importlib, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fitz


class FakeDC:
    def __init__(self, log, fail_on_page=None): self.log, self.fail_on_page, self.pages = log, fail_on_page, 0
    def StartDoc(self, n): self.log.append("StartDoc")
    def EndDoc(self): self.log.append("EndDoc")
    def AbortDoc(self): self.log.append("AbortDoc")
    def StartPage(self):
        self.pages += 1; self.log.append("StartPage")
        if self.fail_on_page and self.pages == self.fail_on_page: raise RuntimeError("spooler error")
    def EndPage(self): self.log.append("EndPage")
    def GetDeviceCaps(self, k): return {8: 2480, 10: 3508, 88: 300, 90: 300}[k]
    def GetHandleOutput(self): return 0
    def DeleteDC(self): self.log.append("DeleteDC")


def install(duplex_ok=True, fail_on_page=None, refuse=False, queue_duplex=1):
    log, state = [], {"devmodes": []}
    ns = types.SimpleNamespace
    con = ns(DC_DUPLEX=7, DMDUP_VERTICAL=2, DM_DUPLEX=0x1000, DM_IN_BUFFER=8, DM_OUT_BUFFER=2)
    dm = ns(Duplex=1, Fields=0)
    w32print = types.ModuleType("win32print")
    w32print.GetDefaultPrinter = lambda: "HP"
    w32print.OpenPrinter = lambda n: 1
    w32print.ClosePrinter = lambda h: None
    w32print.GetPrinter = lambda h, l: {"pPortName": "IP_1", "pDevMode": ns(Duplex=queue_duplex)}
    w32print.DeviceCapabilities = lambda *a: 1 if duplex_ok else 0
    def docprops(hwnd, ph, name, out, inp, mode):
        if mode == 0: return ns(Duplex=queue_duplex, Fields=0)
        if refuse: raise RuntimeError("driver rejected DEVMODE")
        return dm
    w32print.DocumentProperties = docprops
    w32ui = types.ModuleType("win32ui"); w32ui.CreateDCFromHandle = lambda h: state.setdefault("dc", FakeDC(log, fail_on_page))
    w32gui = types.ModuleType("win32gui")
    def create_dc(drv, dev, devmode): state["devmodes"].append(devmode); log.append("dc:" + dev); return 99
    w32gui.CreateDC = create_dc
    w32con = types.ModuleType("win32con"); w32con.__dict__.update(con.__dict__)
    imgwin = types.ModuleType("PIL.ImageWin")
    imgwin.Dib = lambda im: ns(draw=lambda *a: log.append("draw:%s" % (im.getpixel((10, 10)),)))
    for n, m in [("win32print", w32print), ("win32ui", w32ui), ("win32gui", w32gui), ("win32con", w32con), ("PIL.ImageWin", imgwin)]:
        sys.modules[n] = m
    import printer; importlib.reload(printer)
    printer.os = ns(name="nt", environ={"PRINTER_NAME": "HP"})
    return printer, log, state


def pdf(pages):
    d = fitz.open()
    for i in range(pages): d.new_page(width=595.28, height=841.89).insert_text((50, 50), "p%d" % i)
    return d.tobytes()


class PrinterTests(unittest.TestCase):
    def test_one_sided_forces_simplex_devmode(self):
        p, log, st = install(queue_duplex=2)       # queue saved as two-sided, job still asks for one-sided
        self.assertEqual(p.print_pdf_from_memory(pdf(2), 1, "one", "color"), "")
        self.assertEqual(st["devmodes"][0].Duplex, 1); self.assertEqual(log.count("StartPage"), 2); self.assertIn("EndDoc", log)

    def test_one_sided_refused_on_duplex_queue_leaves_backs_blank(self):
        p, log, st = install(refuse=True, queue_duplex=2)
        note = p.print_pdf_from_memory(pdf(2), 1, "one")
        self.assertEqual(log.count("StartPage"), 4)            # 2 pages + 2 blank backs
        self.assertIn("blank", note); self.assertEqual(st["devmodes"], [None])

    def test_one_sided_refused_on_simplex_queue_prints_plain(self):
        p, log, st = install(refuse=True, queue_duplex=1)
        self.assertEqual(p.print_pdf_from_memory(pdf(2), 1, "one"), ""); self.assertEqual(log.count("StartPage"), 2)

    def test_two_sided_refused_but_queue_is_duplex_is_still_two_sided(self):
        p, log, st = install(refuse=True, queue_duplex=2)
        self.assertEqual(p.print_pdf_from_memory(pdf(3), 2, "two"), "")
        self.assertEqual(log.count("StartPage"), 7)            # 6 pages + 1 spacer between copies

    def test_two_sided_requests_vertical_duplex(self):
        p, log, st = install()
        self.assertEqual(p.print_pdf_from_memory(pdf(2), 1, "two"), "")
        self.assertEqual(st["devmodes"][0].Duplex, 2)

    def test_two_sided_falls_back_with_note_when_driver_refuses(self):
        p, log, st = install(duplex_ok=False, queue_duplex=1)
        note = p.print_pdf_from_memory(pdf(1), 1, "two")
        self.assertIn("one-sided", note); self.assertEqual(st["devmodes"], [None]); self.assertEqual(log.count("StartPage"), 1)

    def test_odd_pages_two_copies_duplex_adds_blank_between_copies(self):
        p, log, st = install()
        p.print_pdf_from_memory(pdf(3), 2, "two")
        self.assertEqual(log.count("StartPage"), 3 * 2 + 1)      # 6 pages + 1 blank spacer

    def test_even_pages_no_spacer_and_one_sided_no_spacer(self):
        p, log, st = install(); p.print_pdf_from_memory(pdf(2), 2, "two"); self.assertEqual(log.count("StartPage"), 4)
        p, log, st = install(); p.print_pdf_from_memory(pdf(3), 2, "one"); self.assertEqual(log.count("StartPage"), 6)

    def test_black_and_white_is_grey(self):
        p, log, st = install(); p.print_pdf_from_memory(pdf(1), 1, "one", "bw")
        d = [x for x in log if x.startswith("draw:")][0]; self.assertIsInstance(eval(d[5:]), int)   # 8-bit grey image, not RGB

    def test_colour_job_stays_rgb(self):
        p, log, st = install(); p.print_pdf_from_memory(pdf(1), 1, "one", "color")
        d = [x for x in log if x.startswith("draw:")][0]; self.assertIsInstance(eval(d[5:]), tuple)

    def test_per_job_printer_name_is_used(self):
        p, log, st = install(); p.print_pdf_from_memory(pdf(1), 1, "one", "color", "EPSON L3250")
        self.assertTrue(any("EPSON L3250" in x for x in log), log)

    def test_failure_aborts_job_and_reraises(self):
        p, log, st = install(fail_on_page=2)
        with self.assertRaises(RuntimeError): p.print_pdf_from_memory(pdf(3), 1, "one")
        self.assertIn("AbortDoc", log); self.assertNotIn("EndDoc", log); self.assertIn("DeleteDC", log)


if __name__ == "__main__": unittest.main()
