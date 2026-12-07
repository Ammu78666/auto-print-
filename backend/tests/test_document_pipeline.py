import io, unittest
import fitz
from PIL import Image, ImageDraw

A4P=(595.2756,841.8898)
A4L=(841.8898,595.2756)

class DocumentPipelineTests(unittest.TestCase):
    def test_a4_geometry_and_landscape(self):
        d=fitz.open()
        d.new_page(width=A4P[0],height=A4P[1])
        p=d.load_page(0)
        self.assertAlmostEqual(p.rect.width,595.2756,places=2)
        portrait_width,portrait_height=p.rect.width,p.rect.height
        self.assertAlmostEqual(portrait_height,841.8898,places=2)
        d.new_page(width=A4L[0],height=A4L[1])
        q=d.load_page(1)
        self.assertGreater(q.rect.width,q.rect.height)
        self.assertGreater(portrait_height,portrait_width)
        d.close()

    def test_image_placement_and_300dpi_raster_dimensions(self):
        im=Image.new("RGB",(2480,3508),"white")
        ImageDraw.Draw(im).rectangle((300,400,900,1000),fill="black")
        buf=io.BytesIO(); im.save(buf,format="PNG")
        d=fitz.open(); p=d.new_page(width=A4P[0],height=A4P[1])
        p.insert_image(p.rect,stream=buf.getvalue(),keep_proportion=True)
        pdf=d.tobytes(); d.close()
        reopened=fitz.open(stream=pdf,filetype="pdf")
        page=reopened[0]
        self.assertAlmostEqual(page.rect.width,595.2756,places=2)
        pix=page.get_pixmap(matrix=fitz.Matrix(300/72,300/72),alpha=False)
        self.assertEqual((pix.width,pix.height),(2481,3508))
        self.assertEqual(len(reopened),1)
        reopened.close()

    def test_pdf_page_count_and_orientation_preserved(self):
        src=fitz.open()
        src.new_page(width=A4P[0],height=A4P[1]).insert_text((50,50),"portrait")
        src.new_page(width=A4L[0],height=A4L[1]).insert_text((50,50),"landscape")
        raw=src.tobytes(); src.close()
        d=fitz.open(stream=raw,filetype="pdf")
        out=fitz.open()
        for page in d:
            r=page.rect; landscape=r.width>r.height
            np=out.new_page(width=A4L[0] if landscape else A4P[0],
                            height=A4L[1] if landscape else A4P[1])
            np.show_pdf_page(np.rect,d,page.number,keep_proportion=True)
        self.assertEqual(len(out),2)
        self.assertGreater(out[1].rect.width,out[1].rect.height)
        out.close(); d.close()

if __name__=="__main__": unittest.main()
