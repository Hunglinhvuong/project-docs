import json
import re
import unicodedata

from database.db import get_db_connection, row_to_dict
from services.validation_service import data_hash_for_fields, project_changed_fields, validate_project_payload
from services.template_service import (
    DEFAULT_PROJECT_TYPE,
    affected_documents_for_change,
    document_project_type,
    load_document_mapping,
    load_field_mapping,
    load_project_types,
)


def normalize_project_short_name(value):
    if value is None:
        return ''
    text = unicodedata.normalize('NFKD', str(value))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    text = text.strip().lower()
    text = text.replace(' ', '')
    text = re.sub(r'[^a-z0-9]+', '', text)
    return text


def list_projects():
    conn = get_db_connection()
    rows = conn.execute(
        'SELECT * FROM projects ORDER BY updated_at DESC, id DESC'
    ).fetchall()
    conn.close()
    return [row_to_dict(r) for r in rows]


def get_project(project_id):
    conn = get_db_connection()
    row = conn.execute('SELECT * FROM projects WHERE id = ?', (project_id,)).fetchone()
    conn.close()
    if row is None:
        return None
    result = row_to_dict(row)
    result['data'] = json.loads(result['data_json']) if result['data_json'] else {}
    return result


def get_project_by_code(project_code):
    conn = get_db_connection()
    row = conn.execute('SELECT * FROM projects WHERE project_code = ?', (project_code,)).fetchone()
    conn.close()
    if row is None:
        return None
    result = row_to_dict(row)
    result['data'] = json.loads(result['data_json']) if result['data_json'] else {}
    return result


def create_project(payload):
    project_types = load_project_types()
    project_code = str(payload.get('project_code', '')).strip()
    project_name = normalize_project_short_name(payload.get('project_name', ''))
    project_type = str(payload.get('project_type') or DEFAULT_PROJECT_TYPE).strip()
    if not project_code or not project_name:
        raise ValueError('Mã dự án và tên viết tắt dự án không được để trống.')
    if project_type not in project_types:
        raise ValueError('Loại hồ sơ không hợp lệ.')
    field_mapping = load_field_mapping(project_type)

    payload = dict(payload)
    payload['project_name'] = project_name
    payload['ten_du_an'] = payload.get('ten_du_an') or project_name

    clean_payload = validate_project_payload(payload, field_mapping)
    conn = get_db_connection()
    try:
        conn.execute(
            'INSERT INTO projects (project_code, project_name, project_type, data_json, schema_version, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, 1, ?, datetime("now"), datetime("now"))',
            (project_code, project_name, project_type, json.dumps(clean_payload, ensure_ascii=False), 'system')
        )
        conn.commit()
    finally:
        conn.close()
    return get_project_by_code(project_code)


def update_project(project_id, payload):
    existing = get_project(project_id)
    if existing is None:
        raise ValueError('Dự án không tồn tại.')
    project_types = load_project_types()
    payload = dict(payload)
    project_type = str(payload.get('project_type') or existing['project_type']).strip()
    if project_type not in project_types:
        raise ValueError('Loại hồ sơ không hợp lệ.')
    field_mapping = load_field_mapping(project_type)
    project_name = normalize_project_short_name(payload.get('project_name', existing['project_name']))
    if not project_name:
        project_name = existing['project_name']
    payload['project_name'] = project_name
    payload['ten_du_an'] = payload.get('ten_du_an') or existing['data'].get('ten_du_an') or project_name

    clean_payload = validate_project_payload({**existing['data'], **payload}, field_mapping)
    merged = {**existing['data'], **clean_payload}
    merged['ten_du_an'] = merged.get('ten_du_an') or existing['data'].get('ten_du_an') or project_name
    project_code = str(payload.get('project_code', existing['project_code'])).strip()
    changed_fields = project_changed_fields(existing['data'], merged)
    if project_type != existing['project_type']:
        changed_fields.append('project_type')
    conn = get_db_connection()
    try:
        conn.execute(
            'UPDATE projects SET project_code = ?, project_name = ?, project_type = ?, data_json = ?, updated_at = datetime("now") WHERE id = ?',
            (project_code, project_name, project_type, json.dumps(merged, ensure_ascii=False), project_id)
        )
        if changed_fields:
            conn.execute(
                'INSERT INTO project_history (project_id, old_data_json, new_data_json, changed_fields_json, changed_by, changed_at) VALUES (?, ?, ?, ?, ?, datetime("now"))',
                (
                    project_id,
                    json.dumps({**existing['data'], 'project_type': existing['project_type']}, ensure_ascii=False),
                    json.dumps({**merged, 'project_type': project_type}, ensure_ascii=False),
                    json.dumps(changed_fields, ensure_ascii=False),
                    'system',
                )
            )
        conn.commit()
    finally:
        conn.close()
    return get_project(project_id)


def get_project_history(project_id):
    conn = get_db_connection()
    rows = conn.execute(
        'SELECT * FROM project_history WHERE project_id = ? ORDER BY changed_at DESC',
        (project_id,)
    ).fetchall()
    conn.close()
    return [row_to_dict(r) for r in rows]


def get_affected_documents_for_project(project_id, old_data, new_data):
    project = get_project(project_id)
    project_type = project['project_type'] if project else None
    documents = load_document_mapping(project_type) if project_type else load_document_mapping()
    changed_fields = project_changed_fields(old_data, new_data)
    return affected_documents_for_change(
        changed_fields, documents, project_type
    )
