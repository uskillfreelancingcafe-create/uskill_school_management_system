import csv
import io
import re
import zipfile
from decimal import Decimal
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape


_SS_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
_R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
_PKG_REL_NS = 'http://schemas.openxmlformats.org/package/2006/relationships'

_COL_REF_RE = re.compile(r'^([A-Za-z]+)')
_HEADER_SUFFIX_RE = re.compile(r'\s*\(.*?\)\s*$')
_ABSENT_TOKENS = {'a', 'abs', 'absent'}


def clean_mark_display(val):
    """Format a mark/full-marks number cleanly (e.g. 70 -> '70', 65.5 -> '65.5')."""
    if val is None or val == '':
        return ''
    dec = Decimal(str(val))
    if dec == dec.to_integral_value():
        return str(int(dec))
    return format(dec.normalize(), 'f')


def _col_letters_to_index(letters):
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord('A') + 1)
    return idx - 1


def _index_to_col_letters(idx):
    letters = []
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(ord('A') + rem))
    return ''.join(reversed(letters))


def _normalize_header(text):
    cleaned = re.sub(r'\s+', ' ', str(text or '').strip()).lower()
    base = _HEADER_SUFFIX_RE.sub('', cleaned).strip()
    return cleaned, base


def _classify_header(text):
    cleaned, base = _normalize_header(text)
    if not cleaned:
        return None
    if base in {'roll', 'roll no', 'roll no.', 'roll number', 'roll_number', 'roll #'}:
        return 'roll'
    if base in {'name', 'student name', 'full name', 'student'}:
        return 'name'
    if base in {'group', 'academic group'}:
        return 'group'
    if base in {'section', 'sec'}:
        return 'section'
    if base in {'cq', 'written', 'subjective', 'theory'} or cleaned.startswith(('cq ', 'cq(', 'written ', 'written(')):
        return 'cq'
    if base in {'mcq', 'objective'} or cleaned.startswith(('mcq ', 'mcq(')):
        return 'mcq'
    if base in {'practical', 'prac'} or cleaned.startswith(('practical ', 'practical(', 'prac ', 'prac(')):
        return 'practical'
    if base in {'total', 'total marks', 'marks'} or cleaned.startswith(('total ', 'total(')):
        return 'total'
    if base in {'absent', 'is absent', 'status'}:
        return 'absent'
    if base in {'remarks', 'remark', 'comment', 'comments'}:
        return 'remarks'
    return None


def _read_xlsx_rows(raw_bytes):
    """Read rows of string values from the first worksheet of an .xlsx file."""
    ns = {'s': _SS_NS}
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Invalid Excel (.xlsx) file. Please upload a valid .xlsx or .csv file.") from exc

    with zf:
        names = set(zf.namelist())

        shared_strings = []
        if 'xl/sharedStrings.xml' in names:
            ss_root = ET.fromstring(zf.read('xl/sharedStrings.xml'))
            for si in ss_root.findall('s:si', ns):
                shared_strings.append(''.join(t.text or '' for t in si.findall('.//s:t', ns)))

        sheet_path = 'xl/worksheets/sheet1.xml'
        if 'xl/workbook.xml' in names and 'xl/_rels/workbook.xml.rels' in names:
            wb_root = ET.fromstring(zf.read('xl/workbook.xml'))
            rels_root = ET.fromstring(zf.read('xl/_rels/workbook.xml.rels'))
            rels_map = {}
            for rel in rels_root:
                rid = rel.attrib.get('Id')
                target = rel.attrib.get('Target', '')
                if rid and target:
                    target = target.lstrip('/')
                    if not target.startswith('xl/'):
                        target = 'xl/' + target
                    rels_map[rid] = target
            first_sheet = wb_root.find('.//s:sheets/s:sheet', ns)
            if first_sheet is not None:
                rid = first_sheet.attrib.get(f'{{{_R_NS}}}id')
                if rid and rid in rels_map and rels_map[rid] in names:
                    sheet_path = rels_map[rid]

        if sheet_path not in names:
            candidates = sorted(n for n in names if n.startswith('xl/worksheets/') and n.endswith('.xml'))
            if not candidates:
                raise ValueError("No worksheet found inside the uploaded Excel file.")
            sheet_path = candidates[0]

        sheet_root = ET.fromstring(zf.read(sheet_path))
        rows = []
        for row_el in sheet_root.findall('.//s:sheetData/s:row', ns):
            row_dict = {}
            max_col = -1
            fallback_col = 0
            for cell_el in row_el.findall('s:c', ns):
                ref = cell_el.attrib.get('r', '')
                m = _COL_REF_RE.match(ref)
                col_idx = _col_letters_to_index(m.group(1)) if m else fallback_col
                fallback_col = col_idx + 1
                max_col = max(max_col, col_idx)

                cell_type = cell_el.attrib.get('t', '')
                v_el = cell_el.find('s:v', ns)
                is_el = cell_el.find('s:is', ns)

                if cell_type == 's' and v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    val = shared_strings[idx] if 0 <= idx < len(shared_strings) else ''
                elif cell_type == 'inlineStr' and is_el is not None:
                    val = ''.join(t.text or '' for t in is_el.findall('.//s:t', ns))
                elif cell_type == 'b' and v_el is not None and v_el.text is not None:
                    val = 'TRUE' if v_el.text.strip() == '1' else 'FALSE'
                elif cell_type == 'e':
                    err_val = v_el.text if v_el is not None else '#ERROR'
                    raise ValueError(f"Excel formula error ({err_val}) in cell {ref or 'unknown'}.")
                elif v_el is not None and v_el.text is not None:
                    val = v_el.text
                else:
                    val = ''

                row_dict[col_idx] = val.strip() if isinstance(val, str) else str(val).strip()

            if max_col >= 0:
                row_vals = [row_dict.get(i, '') for i in range(max_col + 1)]
                rows.append(row_vals)
            else:
                rows.append([])

        return rows


def _read_csv_rows(raw_bytes):
    text = None
    for encoding in ('utf-8-sig', 'utf-8', 'cp1252', 'latin-1'):
        try:
            text = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("Could not decode CSV file text. Please save as UTF-8 CSV.")

    reader = csv.reader(io.StringIO(text))
    return [[(cell or '').strip() for cell in row] for row in reader]


def parse_marks_spreadsheet(uploaded_file):
    """
    Parse an uploaded .xlsx or .csv marks file in the provided marks sheet format.

    Returns a dict:
      {
        'banner_subject': str or None,
        'columns': {logical_key: col_idx},
        'rows': [
          {
            'row_num': int (1-based Excel/CSV row number),
            'roll_raw': str,
            'name': str,
            'group': str,
            'section': str,
            'cq_raw': str,
            'mcq_raw': str,
            'practical_raw': str,
            'total_raw': str,
            'absent_raw': str,
            'remarks': str,
          }, ...
        ]
      }
    """
    filename = (getattr(uploaded_file, 'name', '') or '').lower()
    raw_bytes = uploaded_file.read()
    if hasattr(uploaded_file, 'seek'):
        try:
            uploaded_file.seek(0)
        except Exception:
            pass

    if not raw_bytes:
        raise ValueError("The uploaded file is empty.")

    if filename.endswith('.csv'):
        raw_rows = _read_csv_rows(raw_bytes)
    elif filename.endswith('.xlsx'):
        raw_rows = _read_xlsx_rows(raw_bytes)
    elif filename.endswith('.xls'):
        raise ValueError("Legacy .xls binary format is not supported. Please save as .xlsx or .csv.")
    else:
        # Auto-detect zip magic vs plain CSV
        if raw_bytes[:2] == b'PK':
            raw_rows = _read_xlsx_rows(raw_bytes)
        else:
            raw_rows = _read_csv_rows(raw_bytes)

    if not raw_rows:
        raise ValueError("No rows found in the uploaded file.")

    # Locate the header row (row 1 is typically the instruction banner, row 2 is headers)
    header_idx = None
    col_map = {}
    for idx, row in enumerate(raw_rows[:12]):
        candidate_map = {}
        for col_i, cell in enumerate(row):
            logical = _classify_header(cell)
            if logical and logical not in candidate_map:
                candidate_map[logical] = col_i
        if 'roll' in candidate_map:
            header_idx = idx
            col_map = candidate_map
            break

    if header_idx is None:
        raise ValueError(
            "Could not find the 'Roll' header column in the uploaded file. "
            "Please use the standard Excel/CSV template format (Roll, Name, Group, CQ/WRITTEN/MCQ/PRACTICAL, Total)."
        )

    banner_subject = None
    if header_idx > 0:
        for prior_row in raw_rows[:header_idx]:
            first_text = next((c.strip() for c in prior_row if c and c.strip()), '')
            if '—' in first_text:
                banner_subject = first_text.split('—', 1)[0].strip()
                break

    def _cell(row, key):
        idx = col_map.get(key)
        if idx is None or idx >= len(row):
            return ''
        return (row[idx] or '').strip()

    parsed_rows = []
    for offset, row in enumerate(raw_rows[header_idx + 1:], start=header_idx + 2):
        if not any(cell.strip() for cell in row):
            continue
        parsed_rows.append({
            'row_num': offset,
            'roll_raw': _cell(row, 'roll'),
            'name': _cell(row, 'name'),
            'group': _cell(row, 'group'),
            'section': _cell(row, 'section'),
            'cq_raw': _cell(row, 'cq'),
            'mcq_raw': _cell(row, 'mcq'),
            'practical_raw': _cell(row, 'practical'),
            'total_raw': _cell(row, 'total'),
            'absent_raw': _cell(row, 'absent'),
            'remarks': _cell(row, 'remarks'),
        })

    return {
        'banner_subject': banner_subject,
        'columns': col_map,
        'rows': parsed_rows,
    }


def is_absent_token(value):
    return str(value or '').strip().lower() in _ABSENT_TOKENS


def get_subject_export_columns(exam_subject):
    """
    Return column specification matching the exact template format:
    Roll, Name, Group, component columns (CQ/WRITTEN, MCQ, PRACTICAL), Total.
    """
    cols = [
        ('roll', 'Roll'),
        ('name', 'Name'),
        ('group', 'Group'),
    ]
    if exam_subject.has_cq:
        cq_label = 'WRITTEN' if (not exam_subject.has_mcq and not exam_subject.has_practical) else 'CQ'
        cols.append(('cq', f"{cq_label} ({clean_mark_display(exam_subject.cq_full_marks)})"))
    if exam_subject.has_mcq:
        cols.append(('mcq', f"MCQ ({clean_mark_display(exam_subject.mcq_full_marks)})"))
    if exam_subject.has_practical:
        cols.append(('practical', f"PRACTICAL ({clean_mark_display(exam_subject.practical_full_marks)})"))
    cols.append(('total', f"Total ({clean_mark_display(exam_subject.full_marks)})"))
    return cols


def build_banner_text(exam_subject, class_level, section=None):
    subject_title = exam_subject.subject.name.upper()
    class_sec = f"{class_level.name} - {section.name}" if section else class_level.name
    return (
        f"{subject_title} — {class_sec} — the marks entered so far. "
        "Correct a box and upload this file to change that mark. "
        "An empty box is a mark not yet entered and uploading it changes nothing; "
        "A is absent. Do not change the Roll column."
    )


def _format_sheet_rows(exam_subject, class_level, section, enrollments, existing_marks):
    cols = get_subject_export_columns(exam_subject)
    banner = build_banner_text(exam_subject, class_level, section)
    headers = [label for _, label in cols]
    keys = [key for key, _ in cols]

    data_rows = []
    for enr in enrollments:
        m = existing_marks.get(enr.student_id)
        is_absent = bool(m and m.is_absent)
        has_entry = m is not None

        row_vals = []
        for key in keys:
            if key == 'roll':
                row_vals.append(('num', enr.roll_number))
            elif key == 'name':
                row_vals.append(('str', enr.student.full_name))
            elif key == 'group':
                row_vals.append(('str', enr.group or 'General'))
            elif key == 'cq':
                if is_absent:
                    row_vals.append(('str', 'A'))
                elif has_entry:
                    row_vals.append(('num', clean_mark_display(m.cq_marks)))
                else:
                    row_vals.append(('empty', ''))
            elif key == 'mcq':
                if is_absent:
                    row_vals.append(('str', 'A'))
                elif has_entry:
                    row_vals.append(('num', clean_mark_display(m.mcq_marks)))
                else:
                    row_vals.append(('empty', ''))
            elif key == 'practical':
                if is_absent:
                    row_vals.append(('str', 'A'))
                elif has_entry:
                    row_vals.append(('num', clean_mark_display(m.practical_marks)))
                else:
                    row_vals.append(('empty', ''))
            elif key == 'total':
                if is_absent:
                    row_vals.append(('str', 'A'))
                elif has_entry:
                    row_vals.append(('num', clean_mark_display(m.marks_obtained)))
                else:
                    row_vals.append(('empty', ''))
        data_rows.append(row_vals)

    return banner, headers, data_rows


def build_marks_csv_bytes(exam_subject, class_level, section, enrollments, existing_marks):
    banner, headers, data_rows = _format_sheet_rows(
        exam_subject, class_level, section, enrollments, existing_marks
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([banner])
    writer.writerow(headers)
    for row in data_rows:
        writer.writerow([val for _, val in row])
    return buf.getvalue().encode('utf-8-sig')


def _xml_inline_str_cell(cell_ref, text, style_idx=None):
    style_attr = f' s="{style_idx}"' if style_idx is not None else ''
    return f'<c r="{cell_ref}" t="inlineStr"{style_attr}><is><t>{escape(str(text))}</t></is></c>'


def _xml_num_cell(cell_ref, num_val, style_idx=None):
    style_attr = f' s="{style_idx}"' if style_idx is not None else ''
    return f'<c r="{cell_ref}"{style_attr}><v>{escape(str(num_val))}</v></c>'


def build_marks_xlsx_bytes(exam_subject, class_level, section, enrollments, existing_marks):
    """Build a valid OOXML .xlsx file matching the provided Marks sheet format."""
    banner, headers, data_rows = _format_sheet_rows(
        exam_subject, class_level, section, enrollments, existing_marks
    )

    col_widths = [8, 28, 18] + [15] * (len(headers) - 3)
    cols_xml = ''.join(
        f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>'
        for i, w in enumerate(col_widths)
    )

    row_xml_parts = [
        f'<row r="1" ht="28" customHeight="1">{_xml_inline_str_cell("A1", banner, style_idx=1)}</row>',
        '<row r="2" ht="20" customHeight="1">'
        + ''.join(
            _xml_inline_str_cell(f'{_index_to_col_letters(c_idx)}2', h, style_idx=2)
            for c_idx, h in enumerate(headers)
        )
        + '</row>',
    ]

    for r_offset, row in enumerate(data_rows, start=3):
        cells = []
        for c_idx, (kind, val) in enumerate(row):
            if kind == 'empty' or val == '':
                continue
            ref = f'{_index_to_col_letters(c_idx)}{r_offset}'
            if kind == 'num':
                cells.append(_xml_num_cell(ref, val))
            else:
                cells.append(_xml_inline_str_cell(ref, val))
        row_xml_parts.append(f'<row r="{r_offset}">{"".join(cells)}</row>')

    last_col = _index_to_col_letters(len(headers) - 1)
    last_row = max(2, 2 + len(data_rows))

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{_SS_NS}">'
        f'<dimension ref="A1:{last_col}{last_row}"/>'
        '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        '</worksheet>'
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_PKG_REL_NS}">'
        f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_SS_NS}" xmlns:r="{_R_NS}">'
        '<sheets><sheet name="Marks" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )

    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_PKG_REL_NS}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{_SS_NS}">'
        '<fonts count="3">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><i/><sz val="10"/><color rgb="FF475569"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFE2E8F0"/></patternFill></fill>'
        '</fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="3">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="0" fontId="2" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '</cellXfs>'
        '</styleSheet>'
    )

    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types_xml)
        zf.writestr('_rels/.rels', rels_xml)
        zf.writestr('xl/workbook.xml', workbook_xml)
        zf.writestr('xl/_rels/workbook.xml.rels', wb_rels_xml)
        zf.writestr('xl/styles.xml', styles_xml)
        zf.writestr('xl/worksheets/sheet1.xml', sheet_xml)
    return out.getvalue()
