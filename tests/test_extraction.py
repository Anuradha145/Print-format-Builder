import io
import unittest

from PIL import Image

from print_studio.extraction import extract_reference


class ExtractionTest(unittest.TestCase):
    def test_valid_image(self):
        stream = io.BytesIO()
        Image.new("RGB", (80, 60), "white").save(stream, "PNG")
        pages = extract_reference(stream.getvalue(), 100000, 5)
        self.assertEqual((pages[0].width, pages[0].height), (80, 60))
        self.assertTrue(pages[0].image.startswith(b"\xff\xd8"))

    def test_invalid_and_oversize(self):
        for data, limit in [(b"not an image", 100), (b"abc", 2), (b"", 100)]:
            with self.assertRaises(ValueError):
                extract_reference(data, limit, 5)

    def test_pdf_renders_and_page_limit_is_enforced(self):
        stream = io.BytesIO()
        first = Image.new("RGB", (80, 60), "white")
        first.save(stream, "PDF", save_all=True, append_images=[first])
        pages = extract_reference(stream.getvalue(), 100000, 2)
        self.assertEqual(len(pages), 2)
        self.assertTrue(pages[0].image.startswith(b"\xff\xd8"))
        with self.assertRaises(ValueError):
            extract_reference(stream.getvalue(), 100000, 1)


if __name__ == "__main__":
    unittest.main()
