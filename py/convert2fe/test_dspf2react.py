from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest

from dspf2react import combine_rsx_code, convert_react_items, extract_type_data, list_file_in_input_source


class DspfReactTest(unittest.TestCase):
    def test_display_only_screen_escapes_jsx_and_has_no_form_handlers(self):
        items = [{"pos": (2, 5), "title": "<Status> & {message}"}]
        source = combine_rsx_code(convert_react_items(items), "ReadOnly", extract_type_data(items, "ReadOnly"))
        self.assertIn("<GridItem col={5} row={2}>", source)
        self.assertIn("&lt;Status&gt; &amp; &#123;message&#125;", source)
        self.assertNotIn("useState", source)
        self.assertNotIn("axios", source)

    def test_cli_catalog_tracks_default_exports_for_multiple_screen_names(self):
        fixture = Path(__file__).parent / "dspf_src" / "FILE1.dspf"
        with TemporaryDirectory() as temp:
            source = Path(temp) / "input"
            output = Path(temp) / "output"
            source.mkdir()
            for name in ("FILE1.dspf", "screen-two.DSPF"):
                shutil.copyfile(fixture, source / name)
            list_file_in_input_source(str(source), str(output))
            catalog = (output / "dspfRoutes.tsx").read_text(encoding="utf-8")
            self.assertIn('from "./FILE1"', catalog)
            self.assertIn('from "./screen-two"', catalog)
            for name in ("FILE1", "screen-two"):
                tsx = (output / f"{name}.tsx").read_text(encoding="utf-8")
                self.assertIn("export default function DspfScreen()", tsx)
                self.assertIn("Object.values(formData)", tsx)
                self.assertNotIn("react-helmet", tsx)
