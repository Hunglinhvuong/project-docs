import hashlib
import json
import os
from pathlib import Path

from docxtpl import DocxTemplate

from config import STORAGE_DIR
from database.db import get_db_connection
from services.template_service import (
    build_render_context,
    compute_template_hash,
    document_project_type,
    ensure_template_valid,
    get_document_template_path,
    load_document_mapping,
    load_field_mapping,
)
from services.validation_service import data_hash_for_fields


def get_document_versions(project_id, document_code):
    conn = get_db_connection()
    rows = conn.execute(
        'SELECT * FROM generated_documents WHERE project_id = ? AND document_code = ? ORDER BY version ASC',
        (project_id, document_code)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_latest_document(project_id, document_code):
    conn = get_db_connection()
    row = conn.execute(
        'SELECT * FROM generated_documents WHERE project_id = ? AND document_code = ? ORDER BY version DESC LIMIT 1',
        (project_id, document_code)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def document_status(project, document_code):
    latest = get_latest_document(project['id'], document_code)
    if latest is None:
        return {'status': 'not_generated', 'message': 'Chưa sinh tài liệu'}
    documents = load_document_mapping(project['project_type'])
    current_data_hash = data_hash_for_fields({
        field: project['data'].get(field, '')
        for field in documents[document_code].get('fields', [])
    })
    if latest['data_hash'] != current_data_hash:
        return {'status': 'stale', 'message': 'Dữ liệu đã thay đổi, cần sinh lại'}
    template_hash = compute_template_hash(
        get_document_template_path(document_code, project['project_type'])
    )
    if latest['template_hash'] != template_hash:
        return {'status': 'stale', 'message': 'Mẫu Word đã thay đổi'}
    return {'status': 'synced', 'message': 'Đồng bộ'}


def _next_version(project_id, document_code):
    conn = get_db_connection()
    row = conn.execute(
        'SELECT COALESCE(MAX(version), 0) AS next_version FROM generated_documents WHERE project_id = ? AND document_code = ?',
        (project_id, document_code)
    ).fetchone()
    conn.close()
    return int(row['next_version']) + 1


def _storage_filename(project, template_path, version):
    project_name = (project or {}).get('project_name', 'project')
    template_name = Path(template_path).stem
    return f'{template_name}_{project_name}_v{version:03d}.docx'


def generate_document(project, document_code, created_by='system'):
    documents = load_document_mapping(project['project_type'])
    if document_code not in documents:
        raise ValueError('Mẫu tài liệu không thuộc loại hồ sơ của dự án.')
    document_config = documents[document_code]
    if document_project_type(document_config, project['project_type']) != project['project_type']:
        raise ValueError('Mẫu tài liệu không thuộc loại hồ sơ của dự án.')
    template_path = ensure_template_valid(document_code, project['project_type'])
    target_dir = STORAGE_DIR / str(project['project_code']) / document_code
    target_dir.mkdir(parents=True, exist_ok=True)
    version = _next_version(project['id'], document_code)
    output_name = _storage_filename(project, template_path, version)
    output_path = target_dir / output_name
    context = build_render_context(project['data'], document_code, project['project_type'])
    doc = DocxTemplate(str(template_path))
    doc.render(context)
    doc.save(str(output_path))

    file_hash = hashlib.sha256(output_path.read_bytes()).hexdigest()
    data_snapshot = {field: project['data'].get(field, '') for field in document_config.get('fields', [])}
    data_hash = data_hash_for_fields(data_snapshot)
    template_hash = compute_template_hash(template_path)
    conn = get_db_connection()
    conn.execute(
        'INSERT INTO generated_documents (project_id, document_code, version, file_path, data_snapshot_json, data_hash, template_hash, file_hash, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "draft", ?, datetime("now"))',
        (project['id'], document_code, version, str(output_path), json.dumps(data_snapshot, ensure_ascii=False), data_hash, template_hash, file_hash, created_by)
    )
    conn.commit()
    conn.close()
    return {'document_code': document_code, 'version': version, 'path': str(output_path)}


def generate_all_documents(project, document_codes=None, created_by='system'):
    documents = load_document_mapping(project['project_type'])
    if document_codes is None:
        document_codes = [
            code for code, cfg in documents.items()
            if cfg.get('enabled', True)
            and document_project_type(cfg, project['project_type']) == project['project_type']
        ]
    result = []
    for code in document_codes:
        if (
            code in documents
            and documents[code].get('enabled', True)
            and document_project_type(documents[code], project['project_type']) == project['project_type']
        ):
            result.append(generate_document(project, code, created_by))
    return result


def update_document_status(project_id, document_code, status):
    valid = {'draft', 'review', 'issued', 'superseded'}
    if status not in valid:
        raise ValueError(f'Trạng thái không hợp lệ: {status}')
    conn = get_db_connection()
    try:
        conn.execute(
            '''
            UPDATE generated_documents
            SET status = ?
            WHERE project_id = ? AND document_code = ?
            AND version = (
                SELECT MAX(version)
                FROM generated_documents
                WHERE project_id = ? AND document_code = ?
            )
            ''',
            (status, project_id, document_code, project_id, document_code)
        )
        conn.commit()
    finally:
        conn.close()
    return get_latest_document(project_id, document_code)
