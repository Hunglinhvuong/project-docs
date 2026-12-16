import hashlib
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from config import (
    DEFAULT_PROJECT_TYPE,
    LEGACY_DOCUMENTS_PATH,
    LEGACY_FIELD_MAPPING_PATH,
    PROJECT_TYPES_PATH,
    TEMPLATE_DIR,
    project_type_config_dir,
    project_type_template_dir,
)
from services.validation_service import render_project_context


def _type_config_file(project_type, filename, legacy_path):
    path = project_type_config_dir(project_type) / filename
    if path.exists():
        return path
    if project_type == DEFAULT_PROJECT_TYPE and legacy_path.exists():
        return legacy_path
    return path


def load_field_mapping(project_type=DEFAULT_PROJECT_TYPE):
    field_mapping_path = _type_config_file(
        project_type, 'field_mapping.json', LEGACY_FIELD_MAPPING_PATH
    )
    with open(field_mapping_path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def load_document_mapping(project_type=DEFAULT_PROJECT_TYPE):
    documents_path = _type_config_file(project_type, 'documents.json', LEGACY_DOCUMENTS_PATH)
    with open(documents_path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def load_project_types():
    with open(PROJECT_TYPES_PATH, 'r', encoding='utf-8') as fh:
        project_types = json.load(fh)
    if not isinstance(project_types, dict) or DEFAULT_PROJECT_TYPE not in project_types:
        raise ValueError('Cấu hình loại hồ sơ phải có loại mặc định fiber_investment.')
    return project_types


def document_project_type(document_config, project_type=DEFAULT_PROJECT_TYPE):
    return document_config.get('project_type', project_type)


def get_document_template_path(document_code, project_type=DEFAULT_PROJECT_TYPE):
    documents = load_document_mapping(project_type)
    template_name = documents[document_code]['template']
    template_file = Path(template_name)
    if template_file.is_absolute() or '..' in template_file.parts:
        raise ValueError(f'Đường dẫn template không hợp lệ: {template_name}')
    template_path = project_type_template_dir(project_type) / template_file
    if not template_path.exists():
        template_path = TEMPLATE_DIR / template_file
    if not template_path.exists():
        raise FileNotFoundError(f'Template Word không tồn tại: {template_name}')
    return template_path


def list_document_codes():
    return list(load_document_mapping().keys())


def affected_documents_for_change(changed_fields, documents, project_type=None):
    affected = []
    for code, config in documents.items():
        if not config.get('enabled', True):
            continue
        if project_type and document_project_type(config) != project_type:
            continue
        if set(changed_fields) & set(config.get('fields', [])):
            affected.append(code)
    return affected


def collect_placeholder_names(document_path):
    with zipfile.ZipFile(document_path) as zf:
        xml_bytes = zf.read('word/document.xml')
    root = ET.fromstring(xml_bytes)
    placeholders = set()
    for paragraph in root.iter('{*}p'):
        text_parts = []
        for text_node in paragraph.iter('{*}t'):
            text_parts.append(text_node.text or '')
        full_text = ''.join(text_parts)
        for match in re.finditer(r'\{\{\s*([A-Za-z0-9_]+)\s*\}\}', full_text):
            placeholders.add(match.group(1))
    return sorted(placeholders)


def normalize_template_placeholders(template_path):
    with zipfile.ZipFile(template_path, 'r') as zf:
        xml = zf.read('word/document.xml')
    root = ET.fromstring(xml)
    changed = False
    for paragraph in root.iter('{*}p'):
        runs = list(paragraph)
        if not runs:
            continue
        fragments = []
        for run in runs:
            text = ''.join(node.text or '' for node in run.iter('{*}t'))
            if text:
                fragments.append((run, text))
        combined = ''.join(text for _, text in fragments)
        if '{{' not in combined or '}}' not in combined:
            continue
        pattern = re.compile(r'\{\{\s*([A-Za-z0-9_]+)\s*\}\}')
        if pattern.search(combined):
            for run in runs:
                paragraph.remove(run)
            first_run = None
            if fragments:
                first_run = fragments[0][0]
                first_run.text = ''
                for child in list(first_run):
                    first_run.remove(child)
            new_run = ET.Element('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}r')
            if first_run is not None:
                for attr_name, attr_value in first_run.attrib.items():
                    new_run.set(attr_name, attr_value)
            text_node = ET.SubElement(new_run, '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')
            text_node.text = combined
            paragraph.append(new_run)
            changed = True
    if not changed:
        return template_path
    temp_path = template_path.with_suffix('.normalized.docx')
    with zipfile.ZipFile(temp_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf_out:
        for item in zf.infolist():
            if item.filename == 'word/document.xml':
                zf_out.writestr(item.filename, ET.tostring(root, encoding='utf-8', xml_declaration=True))
            else:
                zf_out.writestr(item.filename, zf.read(item.filename))
    return temp_path


def ensure_template_valid(document_code, project_type=DEFAULT_PROJECT_TYPE):
    template_path = get_document_template_path(document_code, project_type)
    placeholders = collect_placeholder_names(template_path)
    field_mapping = load_field_mapping(project_type)
    undefined = sorted(set(placeholders) - set(field_mapping.keys()))
    if undefined:
        raise ValueError(
            f'Tempelat {document_code} chứa biến chưa khai báo trong field_mapping.json: {undefined}'
        )
    return template_path


def compute_template_hash(template_path):
    return hashlib.sha256(template_path.read_bytes()).hexdigest()


def build_render_context(project_data, document_code, project_type=DEFAULT_PROJECT_TYPE):
    document_config = load_document_mapping(project_type)[document_code]
    field_mapping = load_field_mapping(project_type)
    return render_project_context(project_data, field_mapping, document_config.get('fields', []))


def data_hash_for_document(project_data, document_code, project_type=DEFAULT_PROJECT_TYPE):
    document_config = load_document_mapping(project_type)[document_code]
    subset = {field: project_data.get(field, '') for field in document_config.get('fields', [])}
    import hashlib
    return hashlib.sha256(json.dumps(subset, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
