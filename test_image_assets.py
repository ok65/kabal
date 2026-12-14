"""Exercise picture imports and the offline cable project format."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from cable_project import new_section, parse_project
from image_assets import decode_image, import_image, validate_images


class ImageAssetTests(unittest.TestCase):
    def test_embedded_images_survive_offline_round_trip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.png"
            Image.new("RGBA", (2000, 500), (20, 30, 40, 0)).save(path)
            record = import_image(path, 120)
        self.assertEqual(record["source"], str(path))
        record["caption"] = "Mating face"
        cable, notes = new_section("cable"), new_section("notes")
        cable["ends"][0]["images"] = [record]
        notes["images"] = [record, dict(record, source="https://example.org/image")]
        data = {"version": 3, "sections": [cable, notes]}
        with patch("image_assets.urlopen", side_effect=AssertionError):
            checked = parse_project(data)["sections"]
        self.assertEqual(checked, data["sections"])
        self.assertNotIn("images", checked[0]["ends"][1])
        with decode_image(checked[1]["images"][1]) as picture:
            self.assertEqual(picture.size, (1800, 450))
            self.assertEqual(picture.getpixel((0, 0))[3], 0)

    def test_download_and_clipboard(self):
        url = "https://example.org/image"
        photo = Image.new("RGB", (80, 20), "blue")
        response = BytesIO()
        photo.save(response, "JPEG")
        response.seek(0)
        response.geturl = lambda: url
        with patch("image_assets.urlopen", return_value=response) as get:
            record = import_image(url, 100)
        self.assertGreater(get.call_args.kwargs["timeout"], 0)
        self.assertEqual(record["source"], url)
        self.assertEqual(decode_image(record).size, (80, 20))
        with patch("image_assets.ImageGrab.grabclipboard", return_value=photo):
            pasted = import_image(None, 200)
        self.assertEqual(pasted["source"], "")
        self.assertEqual(decode_image(pasted).getpixel((0, 0)), (0, 0, 255))

    def test_invalid_inputs(self):
        with patch("image_assets.ImageGrab.grabclipboard", return_value=None):
            with self.assertRaises(ValueError):
                import_image(None, 100)
        with patch("image_assets.ImageGrab.grabclipboard", return_value=Image.new("RGB", (1, 1))):
            record = import_image(None, 186)
        for invalid in ([record, record], [dict(record, width=187)], [dict(record, width=True)],
                        [dict(record, data="garbage")], [dict(record, caption=1)], None,
                        [dict(record, caption="x" * 121)], [dict(record, caption="1\n2")]):
            with self.assertRaises(ValueError):
                validate_images(invalid, connector=True)
        with self.assertRaises(ValueError):
            import_image("ftp://example.org/file", 100)

    def test_oversized_download(self):
        url = "http://example.org/image"
        response = BytesIO(b"x" * 500)
        response.geturl = lambda: url
        with patch("image_assets._MAX_INPUT", 400), patch("image_assets.urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "20 MiB"):
                import_image(url, 120)
