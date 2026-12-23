from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import unittest

from dspf2react import (combine_rsx_code, convert_react_items, extract_map_items, extract_type_data,
                        list_file_in_input_source, parse_dds_items, read_screen_size)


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

    def test_tool_timestamp_comments_are_not_items_and_dspsiz_sets_the_grid(self):
        # RDi writes "A*%%TS  SD  20161201  100328 ..." comments: they were read as row 20161201, column 100328.
        source = "\n".join([
            "     A*%%TS  SD  20161201  100328  VTAQUIN     REL-V7R1M0  5770-WDS",
            "     A                                      DSPSIZ(24 80 *DS3)",
            "     A N01                                  DSPSIZ(27 132 *DS4)",
            "     A          R FMT01",
            "     A*%%TS  SD  20161201  100051  VTAQUIN     REL-V7R1M0  5770-WDS",
            "     A                                  2  4'Title'",
            "",
        ])
        with TemporaryDirectory() as temp:
            path = Path(temp) / "T.dspf"
            path.write_text(source, encoding="utf-8")
            self.assertEqual((27, 132), read_screen_size(str(path)))
            items = extract_map_items(str(path))
            self.assertFalse(any(20161201 in [int(v) for v in item.get("pos", [])] for item in items if item.get("pos")))
            tsx = combine_rsx_code(convert_react_items(items), "T", extract_type_data(items, "T"), (27, 132))
            self.assertIn("repeat(132, 0.75rem)", tsx)
            self.assertIn("repeat(27, 1.75rem)", tsx)
            self.assertNotIn("20161201", tsx)

    def test_screen_without_dspsiz_is_24_by_80(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "N.dspf"
            path.write_text("     A          R FMT01\n     A                                  1  2'X'\n", encoding="utf-8")
            self.assertEqual((24, 80), read_screen_size(str(path)))

    def test_records_are_kept_apart_and_the_subfile_goes_with_its_control_record(self):
        source = "\n".join([
            "     A                                      DSPSIZ(24 80 *DS3)",
            "     A          R SFL01                     SFL",
            "     A            ARID           5A  O  7  7",
            "     A          R CTL01                     SFLCTL(SFL01)",
            "     A                                      CF06(06 'Create')",
            "     A                                  1  2'List screen'",
            "     A                                      COLOR(BLU)",
            "     A          R FMT02",
            "     A                                  1  2'Detail screen'",
            "     A            ARDESC        30A  B  3 10",
            "     A                                  5  2'A long text that is +",
            "     A                                      continued'",
            "",
        ])
        with TemporaryDirectory() as temp:
            path = Path(temp) / "R.dspf"
            path.write_text(source, encoding="utf-8")
            items = parse_dds_items(str(path))
            self.assertEqual(["CTL01", "CTL01", "FMT02", "FMT02", "FMT02"], [i["record"] for i in items])
            titles = [i.get("title") for i in items if not i.get("name")]
            self.assertEqual(["List screen", "Detail screen", "A long text that is continued"], titles)
            tsx = combine_rsx_code(convert_react_items(items), "R", extract_type_data(items, "R"))
            self.assertIn('record="CTL01"', tsx)
            self.assertIn('record="FMT02"', tsx)
            self.assertNotIn("COLOR(BLU)", tsx)
