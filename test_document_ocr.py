import unittest
from document_ocr import extract_fields,kind,recognize,capabilities
class OCRTests(unittest.TestCase):
    def test_fields(self):
        f=extract_fields("ТТН № 001-23\nДата: 19.12.2026\nГруз: Уголь\nОбъём: 12,5 м³\nГосномер: А123ВС 65\nПоставщик: Тест")
        self.assertEqual(f, {"number":"001-23","date":"2026-12-19","material":"Уголь","volume":"12.5","unit":"м³","vehicle":"А123ВС 65","supplier":"Тест"})
        self.assertEqual(extract_fields("Unknown")["unit"],"")
        self.assertEqual(extract_fields("Масса: 10 т")["unit"],"т")
        with self.assertRaises(ValueError): kind(b"not a document")
    def test_digital_pdf(self):
        try: import fitz
        except ImportError: self.skipTest("PyMuPDF optional")
        doc=fitz.open()
        page=doc.new_page()
        page.insert_text((60,60),"Waybill # 1234\nDate: 19.12.2026\nCargo: Coal\nWeight: 12 t\nSupplier: Example")
        result=recognize(doc.tobytes())
        self.assertEqual(result["fields"]["number"],"1234")
        self.assertEqual(result["fields"]["unit"],"т")
    def test_image(self):
        if not capabilities()["ocr"]: self.skipTest("Tesseract optional")
        try:
            from PIL import Image,ImageDraw,ImageFont
            from io import BytesIO
        except ImportError: self.skipTest("Pillow test fixture optional")
        try: font=ImageFont.truetype("DejaVuSans.ttf",44)
        except OSError: self.skipTest("Font optional")
        image=Image.new("RGB",(1100,450),"white")
        ImageDraw.Draw(image).multiline_text((40,30),"Waybill # 1234\nDate: 19.12.2026\nCargo: Coal\nWeight: 12 t\nSupplier: Example",fill="black",font=font,spacing=15)
        buf=BytesIO();image.save(buf,format="PNG")
        result=recognize(buf.getvalue())
        self.assertEqual(result["fields"]["number"],"1234")
        self.assertEqual(result["fields"]["volume"],"12")
if __name__=="__main__": unittest.main()
