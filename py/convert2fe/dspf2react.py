
import argparse
import os
import re
import json
import codecs
from html import escape


def get_value(search_result):
    """
    Extracts a value from a search result.

    Args:
    - search_result (str): The search result string.

    Returns:
    - str: Extracted value.
    """
    value = ""
    if search_result.find("=") == -1:
        find_match = re.compile(r"'(.*?)'").search(search_result)
        if find_match:
            value = find_match.group(0)
    elif not search_result.find(")") == -1:
        value = (
            search_result[search_result.find("=") + 1 :]
            .replace("(", "")
            .replace(")", "")
            .split(",")
        )
    elif search_result.find(")") == -1:
        value = search_result[search_result.find("=") + 1 :]
    if value[0] == "'" and value[-1] == "'":
        value = value.removeprefix("'").removesuffix("'")
    return value


def extract_property(current_item):
    """
    Extracts properties (position, type, length, name, title) from DSPF item definitions.

    Args:
    - current_item (str): DSPF item definition string.

    Returns:
    - dict: Dictionary containing extracted properties.
    """
    data = {}
    line = re.sub(r"A\*{0,1}\s{1,2}\d*\s+", "A         ", current_item)
    pattern_case_just_position_and_value = re.compile(r"A\*{0,1}\s+\d+\s{1,2}\d+")
    if pattern_case_just_position_and_value.search(current_item):
        pattern = re.compile(r"\s+\d+\s{1,2}\d+")
        result = pattern.search(line)
        final_result = (
            [
                position
                for position in result.group(0).strip().split(" ")
                if not position == ""
            ]
            if result
            else None
        )
        data["pos"] = final_result

        pattern = re.compile(r"\d+\s{0,3}\'.*\'", re.DOTALL)
        result = pattern.search(line)
        final_result = (
            re.sub(
                r"[\n\r\+\-\']",
                "",
                re.sub("\\d*'", "", re.sub(r"\s*A\*{0,1}\s+", "", result.group(0))),
            )
            if result
            else None
        )
        data["title"] = final_result
    else:
        pattern = re.compile(r"\s+\d+\s{1,2}\d+")
        result = pattern.search(line)
        final_result = (
            [
                position
                for position in result.group(0).strip().split(" ")
                if not position == ""
            ]
            if result
            else None
        )
        data["pos"] = final_result

        pattern = re.compile(r"\s+\d*[BIO\s]\s+\d+\s{1,2}\d+")
        result = pattern.search(line)
        final_result = (
            re.sub(r"\s+\d+\s{1,2}\d+", "", result.group(0)).strip() if result else None
        )
        data["type"] = (
            re.sub(r"[^IOB]", "", str(final_result))
            if not re.sub(r"[^IOB]", "", str(final_result)) == ""
            else None
        )

        pattern = re.compile(r"\s+[0-9]*[A-Z]*\s+\d*[BIO\s]\s+\d+\s{1,2}\d+")
        result = pattern.search(line)
        final_result = (
            re.sub(r"\s+\d*[BIO\s]\s+\d+\s{1,2}\d+", "", result.group(0).strip())
            if result
            else None
        )
        data["length"] = (
            re.sub(r"[^0-9]", "", str(final_result))
            if not re.sub(r"[^0-9]", "", str(final_result)) == ""
            else None
        )

        pattern = re.compile(r"\s+[0-9]*[A-Z]*\s+\d*[BIO\s]\s+\d+\s{1,2}\d+")
        pattern2 = re.compile(r"A\*{0,1}\s+\d*\s+")
        result = pattern.search(line)
        result2 = pattern2.search(line)
        final_result = (
            line[result2.span()[1] if result2 else 0 : result.span()[0]]
            if result
            else None
        )
        data["name"] = final_result

        pattern = re.compile(r"\d+\s{0,3}\'.*\'", re.DOTALL)
        result = pattern.search(line)
        final_result = (
            re.sub(
                r"[\n\r\+\-\']",
                "",
                re.sub("\\d*'", "", re.sub(r"\s*A\*{0,1}\s+", "", result.group(0))),
            )
            if result
            else None
        )
        data["title"] = final_result
    return data


def is_comment_line(line):
    """DDS comment: an asterisk in column 7 (or a blank line)."""
    return not line.strip() or (len(line) > 6 and line[6] == "*")


def read_screen_size(file_path):
    """
    Rows and columns of the display from DSPSIZ(rows cols *DSn). A file may declare more than one size
    (one per indicator); the grid has to hold the largest. Without DSPSIZ the screen is 24 x 80.
    """
    rows, cols = 24, 80
    found = False
    with codecs.open(file_path, "r", encoding="utf-8") as file:
        for line in file:
            if is_comment_line(line):
                continue
            match = re.search(r"DSPSIZ\(\s*(\d+)\s+(\d+)", line)
            if match:
                if not found:
                    rows, cols = 0, 0
                found = True
                rows = max(rows, int(match.group(1)))
                cols = max(cols, int(match.group(2)))
    return rows, cols


def _dds_columns(line):
    """Split one DDS source line into its fixed columns (name 19-28, length 30-34, usage 38, line 39-41, position 42-44, keywords 45+)."""
    line = line.rstrip("\r\n").ljust(44)
    return {
        "kind": line[16].strip(),
        "name": line[18:28].strip(),
        "length": line[29:34].strip(),
        "usage": line[37].strip(),
        "row": line[38:41].strip(),
        "col": line[41:44].strip(),
        "keywords": line[44:].rstrip(),
        "prefix_blank": not line[6:44].strip(),
    }


def parse_dds_items(file_path):
    """
    Reads the DDS by column. Every item carries the record format it belongs to ("record"); the records of a
    subfile (SFL) are put with their control record (SFLCTL) because the program shows them together.
    Returns [] when the file has no record format, so the caller can fall back to the older reader.
    """
    items = []
    records = []
    sfl_control = {}
    current_record = None
    current = None  # the element that keyword-only lines belong to
    pending = None  # (element, text so far) while a keyword continues on the next line
    with codecs.open(file_path, "r", encoding="utf-8") as file:
        for raw in file:
            if is_comment_line(raw) or len(raw) < 6 or raw[5] != "A":
                continue
            cols = _dds_columns(raw)
            if pending is not None and cols["prefix_blank"] and cols["keywords"].strip():
                element, text = pending
                text = text.rstrip()
                text = text[:-1] + (cols["keywords"].lstrip() if text.endswith("+") else cols["keywords"])
                pending = (element, text) if text.rstrip().endswith(("+", "-")) else None
                element["keywords"] = text
                continue
            pending = None
            has_position = cols["row"].isdigit() and cols["col"].isdigit()
            if cols["kind"] == "R":
                current_record = cols["name"]
                records.append(current_record)
                current = {"keywords": cols["keywords"]}
                current["record"] = current_record
                current["is_record"] = True
            elif cols["kind"] in ("H", "K", "O"):
                current = None
            elif cols["name"] and cols["usage"] != "H" or (cols["name"] and has_position):
                current = {
                    "record": current_record,
                    "name": cols["name"],
                    "type": cols["usage"] or None,
                    "length": cols["length"] if cols["length"].isdigit() else None,
                    "pos": [cols["row"], cols["col"]] if has_position else None,
                    "title": None,
                    "keywords": cols["keywords"],
                }
                items.append(current)
            elif has_position:
                current = {
                    "record": current_record,
                    "pos": [cols["row"], cols["col"]],
                    "title": None,
                    "keywords": cols["keywords"],
                    "constant": True,
                }
                items.append(current)
            elif current is not None and cols["keywords"].strip():
                current["keywords"] = current["keywords"] + "\n" + cols["keywords"]
                continue
            else:
                continue
            if current is not None and cols["keywords"].rstrip().endswith(("+", "-")):
                pending = (current, current["keywords"])
            if current is not None and current.get("is_record"):
                match = re.search(r"SFLCTL\(\s*([A-Za-z0-9_$#@]+)\s*\)", cols["keywords"])
                if match:
                    sfl_control[match.group(1).upper()] = current_record
    if not records:
        return []
    for item in items:
        record = item.get("record")
        if record and record.upper() in sfl_control:
            item["record"] = sfl_control[record.upper()]
    # A record that only holds the function key / message lines (rows 21-24, constants and output fields) and
    # follows a subfile control record is written together with it (OVERLAY), so it belongs on the same screen.
    controls = set(sfl_control.values())
    for index, name in enumerate(records):
        if index == 0 or records[index - 1] not in controls:
            continue
        mine = [i for i in items if i.get("record") == name]
        if mine and all(
            i.get("pos") and int(i["pos"][0]) >= 21 and (not i.get("name") or i.get("type") in (None, "O"))
            for i in mine
        ):
            for item in mine:
                item["record"] = records[index - 1]
    for item in items:
        if item.pop("constant", False):
            match = re.match(r"\s*'((?:[^']|'')*)'", item["keywords"].split("\n")[0])
            if match:
                item["title"] = match.group(1).replace("''", "'")
        item.pop("keywords", None)
    return [item for item in items if item.get("pos") or item.get("name")]


def extract_map_items(file_path):
    """
    Reads a DSPF file and extracts a list of DSPF item properties.

    Args:
    - file_path (str): Path to the DSPF file.

    Returns:
    - list: List of dictionaries containing DSPF item properties.
    """
    parsed = parse_dds_items(file_path)
    if parsed:
        return parsed
    map_items = []
    # codecs.open("myfile.txt","r",encoding='utf-8')
    with codecs.open(file_path, "r", encoding="utf-8") as file:
        current_item = ""
        new_item = ""
        # while True:
        for index, line in enumerate(file):
            # A comment line (an asterisk in column 7) is never a field or a constant. IBM i tools write
            # lines such as "A*%%TS  SD  20161201  100328  USER ..." whose numbers used to be read as a
            # row and a column.
            if is_comment_line(line):
                continue
            pattern = re.compile(r"A\*{0,1}\s+.{2,}\s{1}\d+\s+\d+.*")
            result = pattern.search(line)
            if result:
                new_item += line
            else:
                current_item += line
            if new_item:
                data = extract_property(current_item)
                map_items.append(data)
                current_item = new_item
                new_item = ""
        data = extract_property(current_item)
        map_items.append(data)
        file.close()
    return map_items


def field_access(state, name):
    if re.fullmatch(r"[a-zA-Z_$][a-zA-Z0-9_$]*", name):
        return f"{state}.{name}"
    return f"{state}[{json.dumps(name)}]"


def convert_dspf_item(define_data):
    """
    Converts DSPF item properties to React component code.

    Args:
    - define_data (dict): Dictionary containing DSPF item properties.

    Returns:
    - str: Generated React component code.
    """
    try:
        react_code = ""
        tag = "input" if (define_data.get("type") in ["I", "B"]) else "label"
        record_attr = f' record="{define_data["record"]}"' if define_data.get("record") else ""
        col = int(define_data["pos"][1])
        row = int(define_data["pos"][0])
        tsx_id = (
            f"id='{define_data['name']}'".lower()
            if ("name" in define_data and define_data["name"])
            else ""
        )
        name = (
            f"name='{define_data['name']}'".lower()
            if ("name" in define_data and define_data["name"])
            else ""
        )
        max_length = (
            f'maxLength={{{int(define_data["length"])}}}'
            if ("length" in define_data and define_data["length"])
            else ""
        )
        # receivedData.{define_data.get('name').lower()
        initial = (
            f'value={{{field_access("formData", define_data["name"].lower())} }}'
            if ("name" in define_data and define_data["name"])
            else ""
        )
        initial_output = (
            f"{{{field_access('receivedData', define_data['name'].lower())} }}"
            if define_data.get("name") and define_data.get("type") in {"O", "B"}
            else (
                escape(define_data["title"], quote=False).replace("{", "&#123;").replace("}", "&#125;")
                if ("title" in define_data and define_data["title"])
                else ""
            )
        )

        if tag == "label" and not str(initial_output).strip():
            # Nothing to show: a keyword such as WINDOW(4 25 18 42) was read as a row and a column.
            return ""
        if tag == "label":
            react_code = f"""
        <GridItem col={{{col}}} row={{{row}}}{record_attr}>
            <label {tsx_id}>
                {initial_output}
            </label>
        </GridItem>
            """
        else:
            on_change_function = ""
            on_keydown_function = ""
            if name:
                on_change_function = "onChange={handleInputChange}"
                on_keydown_function = "onKeyDown={handleSubmit}"
            react_code = f"""
        <GridItem col={{{col}}} row={{{row}}}{record_attr}>
            <Input {max_length} {tsx_id} {name} {initial} {on_change_function} {on_keydown_function}/>
        </GridItem>
            """
        return react_code
    except Exception as ex:
        print(ex)
    return


def get_all_field_name(map_items):
    """
    Extracts and filters input fields from the provided map items.

    Args:
    - map_items (list of dict): List of dictionaries representing map items.

    Returns:
    - list of dict: List of dictionaries representing input fields.
    """
    filtered_list = [
        {"name": item.get("name", ""), "type": "text", "jtype": "String", **item}
        for item in map_items
        if "name" in item
        and item["name"]
        and item.get("pos")
        and "type" in item
        and item["type"] in {"I", "B"}
    ]
    unique_names = set()
    unique_list_of_dicts = [
        d
        for d in filtered_list
        if d["name"] not in unique_names and not unique_names.add(d["name"])
    ]
    return unique_list_of_dicts


def get_all_output_field_name(map_items):
    """
    Extracts and filters output fields from the provided map items.

    Args:
    - map_items (list of dict): List of dictionaries representing map items.

    Returns:
    - list of dict: List of dictionaries representing output fields.
    """
    filtered_list = [
        {"name": item.get("name", ""), "type": "text", "jtype": "String", **item}
        for item in map_items
        if "name" in item
        and item["name"]
        and item.get("pos")
        and "type" in item
        and item["type"] in {"O", "B"}
    ]
    unique_names = set()
    unique_list_of_dicts = [
        d
        for d in filtered_list
        if d["name"] not in unique_names and not unique_names.add(d["name"])
    ]
    return unique_list_of_dicts


def extract_type_data(map_items, file_name):
    """
    Extracts type data for React components based on DSPF input and output fields.

    Args:
    - map_items (list of dict): List of dictionaries representing map items.
    - file_name (str): Name of the React component.

    Returns:
    - tuple: React state and handlers, and flags for named input and output controls.
    """
    input_fields = get_all_field_name(map_items)
    # B (both) fields render as inputs. Keep their response typing, without
    # declaring unused output state when the screen has no output controls.
    output_fields = get_all_output_field_name(map_items)
    has_inputs = bool(input_fields)
    has_outputs = any(item.get("type") == "O" and item.get("name") and item.get("pos") for item in map_items)

    def declare_fields(type_name, fields, initial_key):
        keys = {item["name"].lower(): item.get(initial_key) or "" for item in fields}
        members = "\n".join(
            f"    {key if re.fullmatch(r'[a-zA-Z_$][a-zA-Z0-9_$]*', key) else json.dumps(key)}: string,"
            for key in keys
        )
        return f"  type {type_name} = {{\n{members}\n  }};\n", json.dumps(keys, ensure_ascii=False)

    code = []
    if has_outputs:
        declaration, initial = declare_fields("formOutput", output_fields, "initial")
        code.append(declaration)
        output_state = "receivedData, setReceivedData" if has_inputs else "receivedData"
        code.append(f"  const [{output_state}] = useState<formOutput>({initial});\n")
    if has_inputs:
        declaration, initial = declare_fields("formInput", input_fields, "title")
        code.append(declaration)
        response = (
            "const response = await axios.post<formOutput>(url, formData);\n"
            "      setReceivedData(response.data);"
            if has_outputs else "await axios.post(url, formData);"
        )
        endpoint = json.dumps(f"/{file_name.capitalize()}")
        code.append(f"""
  const [formData, setFormData] = useState<formInput>({initial});
  const [submitError, setSubmitError] = useState('');

  const handleInputChange = (event: ChangeEvent<HTMLInputElement>) => {{
    const {{ name, value }} = event.currentTarget;
    setFormData(state => ({{ ...state, [name]: value }}));
  }};

  const handleSubmit = async (event: KeyboardEvent<HTMLInputElement>) => {{
    if (event.key !== 'Enter' || Object.values(formData).some(value => !value)) return;
    event.preventDefault();
    setSubmitError('');
    const baseUrl = (import.meta.env.VITE_API_BASE_URL || '').replace(/\\/$/, '');
    const url = baseUrl + {endpoint};
    try {{
      {response}
    }} catch {{
      setSubmitError('The screen request failed. Check the API connection and try again.');
    }}
  }};
""")
    return "\n".join(code), has_inputs, has_outputs


def convert_react_items(map_items):
    """
    Converts a list of DSPF items to React components.

    Args:
    - map_items (list): List of dictionaries containing DSPF item properties.

    Returns:
    - list: List of generated React component codes.
    """
    react_items = []
    for map_item in map_items:
        if "pos" in map_item and map_item["pos"]:
            converted_item = convert_dspf_item(map_item)
            if converted_item is not None:
                react_items.append(converted_item)
    return react_items


def combine_rsx_code(react_items, component_name, component_data, screen_size=(24, 80)):
    """
    Combines React component code into a complete React component file.

    Args:
    - react_items (list): List of React component codes.
    - component_name (str): Name of the React component.

    Returns:
    - str: Complete React component file code.
    """
    component_data, has_inputs, has_outputs = component_data
    items = "".join(react_items)
    react_imports = ["useEffect"]
    if items:
        react_imports.append("type ReactNode")
    if has_inputs or has_outputs:
        react_imports.append("useState")
    if has_inputs:
        react_imports.extend(["type ChangeEvent", "type KeyboardEvent"])
    has_input_elements = "<Input " in items
    if has_input_elements:
        react_imports.append("type ComponentPropsWithoutRef")
    grid_item = """
function GridItem({ col, row, record, children }: { col: number; row: number; record?: string; children: ReactNode }) {
  return <div data-record={record} style={{ gridColumnStart: col, gridRowStart: row, whiteSpace: 'pre' }}>{children}</div>;
}
""" if items else ""
    input_component = """
function Input({ maxLength, ...props }: ComponentPropsWithoutRef<'input'>) {
  return <input className="rounded-sm border border-slate-400 px-1" style={{ width: `${maxLength ?? 16}ch` }} maxLength={maxLength} {...props} />;
}
""" if has_input_elements else ""
    axios_import = "import axios from 'axios';" if has_inputs else ""
    submit_error = "{submitError && <p role=\"alert\">{submitError}</p>}" if has_inputs else ""
    title = json.dumps(component_name, ensure_ascii=False)
    return f"""import {{ {', '.join(react_imports)} }} from 'react';
{axios_import}
{grid_item}{input_component}
export default function DspfScreen() {{
  useEffect(() => {{
    const previousTitle = document.title;
    document.title = {title};
    return () => {{ document.title = previousTitle; }};
  }}, []);
{component_data}
  return (
    <section className="overflow-x-auto" aria-label={{{title}}}>
      <div style={{{{ display: 'grid', gridTemplateColumns: 'repeat({screen_size[1]}, 0.75rem)', gridTemplateRows: 'repeat({screen_size[0]}, 1.75rem)', gridAutoColumns: '0.75rem', gridAutoRows: '1.75rem', width: 'max-content' }}}}>
        {items}
      </div>
      {submit_error}
    </section>
  );
}}
"""


def parse_dspf_2_tsx(dspf_file, tsx_file):
    """
    Parses a DSPF file and generates a corresponding React component file.

    Args:
    - dspf_file (str): Path to the DSPF file.
    - tsx_file (str): Path to the output React component file.

    Returns:
    - dict: Information about the generated React component.
    """
    desired_object = {}
    try:
        map_items = extract_map_items(dspf_file)
        react_items = convert_react_items(map_items)
        desired_object = {"name": os.path.splitext(os.path.basename(dspf_file))[0]}
        rsx_file_content = combine_rsx_code(
            react_items,
            desired_object["name"],
            extract_type_data(map_items, desired_object["name"]),
            read_screen_size(dspf_file),
        )
        with codecs.open(f"{tsx_file}", "w", encoding="utf-8") as file:
            file.write(f"{rsx_file_content}")
        file.close()
    except Exception as exception:
        print(exception)
        return None
    return desired_object


def process_file_dspf(dspf_file, dspf_directory, react_directory):
    """
    Processes a DSPF file and generates React components.

    Args:
    - dspf_file (str): Path to the DSPF file.
    - dspf_directory (str): Path to the DSPF folder.
    - react_directory (str): Path to the React folder.

    Returns:
    - dict: Information about the generated React component.
    """
    react_path = dspf_file.replace(f"{dspf_directory}", f"{react_directory}")
    tsx_file = os.path.splitext(react_path)[0] + ".tsx"
    tsx_directory = os.path.dirname(tsx_file)
    os.makedirs(tsx_directory, exist_ok=True)
    tsx = parse_dspf_2_tsx(dspf_file, tsx_file)
    if not tsx:
        print(f"\033[91m{dspf_file}\033[0m")
    else:
        relative_path = os.path.relpath(tsx_file, react_directory).replace(os.sep, "/")
        tsx["module"] = f"./{os.path.splitext(relative_path)[0]}"
    return tsx


def export_react_router(dfhmsd, tsx_directory):
    """
    Exports a React Router file based on the generated React components.

    Args:
    - dfhmsd (list): List of dictionaries containing React component information.
    - tsx_directory (str): Path to the directory containing React components.

    Returns:
    - bool: True if successful, False otherwise.
    """
    dfhmsd = [value for value in dfhmsd if value is not None]
    try:
        router_file = os.path.join(tsx_directory, "dspfRoutes.tsx")
        imports = []
        entries = []
        for index, item in enumerate(dfhmsd):
            alias = f"Screen{index}"
            imports.append(f'import {alias} from {json.dumps(item["module"])};')
            entries.append(f'  {{ name: {json.dumps(item["name"])}, component: {alias} }},')
        react_import = "\n".join(imports)
        routes = "\n".join(entries)
        react_code = f"""
import {{ type ElementType }} from 'react';
{react_import}

type DFPSRoutes = {{
  name: string;
  component: ElementType;
}}[];

const dspfRoutes: DFPSRoutes = [
{routes}
];

export default dspfRoutes;
"""
        with open(router_file, "w", encoding="utf8") as tsx_file:
            tsx_file.write(f"{react_code}")
    except Exception as ex:
        print(ex)
        return False
    return True


def list_file_in_input_source(dspf_directory, react_directory):
    """
    Lists and processes all DSPF files in the specified directory.

    Args:
    - dspf_directory (str): Path to the DSPF folder.
    - react_directory (str): Path to the React folder.
    """
    dfhmsd_list = []
    if not os.path.exists(dspf_directory):
        print(f"\033[91mDSPF directory '{dspf_directory}' does not exist.\033[0m")
        return
    if not os.path.exists(react_directory):
        os.makedirs(react_directory)
    dspf_files = []
    for root, dirs, files in os.walk(dspf_directory, followlinks=False):
        for file in files:
            if file.lower().endswith(".dspf"):
                dspf_files.append(os.path.join(root, file))
    for dspf_file in sorted(dspf_files):
        dfhmsd_list.append(
            process_file_dspf(dspf_file, dspf_directory, react_directory)
        )

    if export_react_router(dfhmsd_list, react_directory):
        print("\033[92mExported screen catalog: dspfRoutes.tsx\033[0m")
    else:
        print(f"\033[91mUnable to export router name\033[0m{''}")


def main():
    """
    Main function to execute the DSPF to React conversion.
    """
    os.system("")
    parser = argparse.ArgumentParser(
        description="Process DSPF and React folders using dspf2react.py"
    )
    parser.add_argument("-dspf", help="Path to the DSPF folder", required=True)
    parser.add_argument("-react", help="Path to the React folder", required=True)
    args = parser.parse_args()
    dspf_directory = args.dspf
    react_folder = args.react
    list_file_in_input_source(dspf_directory, react_folder)


if __name__ == "__main__":
    main()
