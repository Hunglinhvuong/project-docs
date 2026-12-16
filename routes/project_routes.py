import csv
import io
import json
import re
import sqlite3
import uuid
from pathlib import Path

from docx import Document
from flask import Blueprint, flash, jsonify, redirect, render_template, request, send_file

from config import (
    DEFAULT_PROJECT_TYPE,
    PROJECT_TYPES_PATH,
    STORAGE_DIR,
    project_type_config_dir,
    project_type_template_dir,
)
from database.db import get_db_connection, initialize_database
from services.document_service import (
    document_status,
    generate_all_documents,
    generate_document,
    get_document_versions,
    get_latest_document,
    update_document_status,
)
from services.project_service import (
    create_project,
    get_project,
    get_project_by_code,
    get_project_history,
    list_projects,
    update_project,
)
from services.template_service import (
    affected_documents_for_change,
    build_render_context,
    document_project_type,
    ensure_template_valid,
    document_project_type,
    load_document_mapping,
    load_field_mapping,
    load_project_types,
)
from services.validation_service import validate_project_payload

main = Blueprint('main', __name__)


def _read_project_import(file_storage):
    filename = file_storage.filename or ''
    extension = Path(filename).suffix.lower()
    if extension not in {'.csv', '.json'}:
        raise ValueError('Chỉ hỗ trợ file CSV hoặc JSON.')

    content = file_storage.read()
    if not content:
        raise ValueError('File nhập dữ liệu đang trống.')
    if len(content) > 5 * 1024 * 1024:
        raise ValueError('File nhập dữ liệu không được vượt quá 5 MB.')

    if extension == '.csv':
        try:
            reader = csv.DictReader(io.StringIO(content.decode('utf-8-sig')))
            headers = [header.strip() if header else '' for header in (reader.fieldnames or [])]
        except (UnicodeDecodeError, csv.Error) as exc:
            raise ValueError('Không đọc được CSV. Vui lòng lưu file theo mã hóa UTF-8.') from exc
        if not headers or any(not header for header in headers):
            raise ValueError('CSV cần có dòng tiêu đề với tên cột.')
        if len(headers) != len(set(headers)):
            raise ValueError('CSV có tên cột bị trùng.')
        records = []
        try:
            for row_number, row in enumerate(reader, start=2):
                if None in row:
                    records.append((row_number, {'_import_error': 'Dòng có nhiều giá trị hơn số cột tiêu đề.'}))
                    continue
                records.append((row_number, {
                    (key.strip() if key else ''): value
                    for key, value in row.items()
                }))
        except csv.Error as exc:
            raise ValueError(f'CSV không hợp lệ: {exc}') from exc
        return records

    try:
        decoded = json.loads(content.decode('utf-8-sig'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Không đọc được JSON. Vui lòng kiểm tra cú pháp và mã hóa UTF-8.') from exc

    if isinstance(decoded, list):
        projects = decoded
    elif isinstance(decoded, dict) and isinstance(decoded.get('projects'), list):
        projects = decoded['projects']
    elif isinstance(decoded, dict) and isinstance(decoded.get('project'), dict):
        projects = [decoded['project']]
    elif isinstance(decoded, dict):
        projects = [decoded]
    else:
        raise ValueError('JSON phải là một dự án, một mảng dự án hoặc object có khóa "projects".')

    records = []
    for row_number, project in enumerate(projects, start=1):
        if not isinstance(project, dict):
            records.append((row_number, {'_import_error': 'Mỗi phần tử JSON phải là một object.'}))
            continue
        if isinstance(project.get('project'), dict):
            project = project['project']
        data = project.get('data', {})
        if not isinstance(data, dict):
            records.append((row_number, {'_import_error': 'Trường "data" phải là một JSON object.'}))
            continue
        payload = dict(data)
        payload.update({
            key: value for key, value in project.items()
            if key != 'data' and key not in {'id', 'created_at', 'updated_at', 'created_by', 'schema_version'}
        })
        records.append((row_number, payload))
    return records


@main.route('/')
def index():
    projects = list_projects()
    project_types = load_project_types()
    q = request.args.get('q', '').strip()
    if q:
        projects = [
            p for p in projects
            if q.lower() in p['project_code'].lower() or q.lower() in p['project_name'].lower()
        ]
    return render_template('web/index.html', projects=projects, project_types=project_types, q=q)


@main.route('/projects/import', methods=['GET', 'POST'])
def import_projects():
    if request.method == 'GET':
        return render_template('web/project_import.html', result=None)

    upload = request.files.get('import_file')
    if upload is None or not upload.filename:
        flash('Vui lòng chọn file CSV hoặc JSON.', 'danger')
        return redirect('/projects/import')

    try:
        records = _read_project_import(upload)
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect('/projects/import')

    if not records:
        flash('File không chứa dự án nào để nhập.', 'warning')
        return redirect('/projects/import')

    result = {'created': 0, 'updated': 0, 'errors': []}
    for row_number, payload in records:
        label = 'Dòng' if Path(upload.filename).suffix.lower() == '.csv' else 'Dự án'
        if '_import_error' in payload:
            result['errors'].append({
                'row': row_number,
                'project_code': '',
                'message': payload['_import_error'],
            })
            continue

        project_type = str(payload.get('project_type') or DEFAULT_PROJECT_TYPE)
        if project_type not in load_project_types():
            unknown_fields = []
            message = 'Loại hồ sơ không hợp lệ.'
        else:
            allowed_fields = set(load_field_mapping(project_type)) | {
                'project_code', 'project_name', 'project_type'
            }
            unknown_fields = sorted(set(payload) - allowed_fields)
            message = ''
        project_code = str(payload.get('project_code', '')).strip()
        if unknown_fields:
            message = f'Trường chưa khai báo trong field_mapping.json: {", ".join(unknown_fields)}'
        if not message and not project_code:
            message = 'Thiếu mã dự án (project_code).'
        if not message:
            try:
                existing = get_project_by_code(project_code)
                if existing is not None:
                    update_project(existing['id'], payload)
                    result['updated'] += 1
                else:
                    create_project(payload)
                    result['created'] += 1
                continue
            except ValueError as exc:
                message = str(exc)
            except sqlite3.IntegrityError:
                existing = get_project_by_code(project_code)
                if existing is None:
                    message = f'Không thể lưu dự án có mã "{project_code}".'
                else:
                    try:
                        update_project(existing['id'], payload)
                        result['updated'] += 1
                        continue
                    except ValueError as exc:
                        message = str(exc)

        result['errors'].append({
            'row': row_number,
            'project_code': project_code,
            'message': f'{label} {row_number}: {message}',
        })

    return render_template('web/project_import.html', result=result)


@main.route('/projects/new', methods=['GET', 'POST'])
def new_project():
    project_types = load_project_types()
    selected_type = request.args.get(
        'project_type', request.form.get('project_type', DEFAULT_PROJECT_TYPE)
    )
    if selected_type not in project_types:
        selected_type = DEFAULT_PROJECT_TYPE
    field_mapping = load_field_mapping(selected_type)
    if request.method == 'POST':
        payload = request.form.to_dict()
        try:
            project = create_project(payload)
            flash('Tạo dự án thành công.', 'success')
            return redirect(f'/projects/{project["id"]}')
        except ValueError as exc:
            flash(str(exc), 'danger')
    return render_template(
        'web/project_form.html', project=None, field_mapping=field_mapping,
        project_types=project_types, default_project_type=DEFAULT_PROJECT_TYPE,
        selected_project_type=selected_type,
        title='Tạo dự án mới'
    )


@main.route('/projects/<int:project_id>')
def project_detail(project_id):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    documents = load_document_mapping(project['project_type'])
    project_types = load_project_types()
    records = []
    for code, config in documents.items():
        if (
            not config.get('enabled', True)
            or document_project_type(config, project['project_type']) != project['project_type']
        ):
            continue
        status = document_status(project, code)
        latest = get_latest_document(project['id'], code)
        records.append({'code': code, 'config': config, 'status': status, 'latest': latest})
    history = get_project_history(project_id)
    return render_template(
        'web/project_detail.html', project=project, documents=records, history=history,
        project_type_name=project_types.get(project['project_type'], project['project_type'])
    )


@main.route('/projects/<int:project_id>/edit', methods=['GET', 'POST'])
def edit_project(project_id):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    project_types = load_project_types()
    selected_type = request.args.get(
        'project_type', request.form.get('project_type', project['project_type'])
    )
    if selected_type not in project_types:
        selected_type = project['project_type']
    field_mapping = load_field_mapping(selected_type)
    if request.method == 'POST':
        payload = request.form.to_dict()
        try:
            updated = update_project(project_id, payload)
            flash('Cập nhật dự án thành công.', 'success')
            return redirect(f'/projects/{updated["id"]}')
        except ValueError as exc:
            flash(str(exc), 'danger')
    return render_template(
        'web/project_form.html', project=project, field_mapping=field_mapping,
        project_types=project_types, default_project_type=DEFAULT_PROJECT_TYPE,
        selected_project_type=selected_type,
        title='Chỉnh sửa dự án'
    )


@main.route('/projects/<int:project_id>/generate', methods=['POST'])
def generate_project_documents(project_id):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    document_codes = request.form.getlist('documents')
    if not document_codes:
        document_codes = None
    try:
        generate_all_documents(project, document_codes or None)
        flash('Sinh hồ sơ thành công.', 'success')
    except (FileNotFoundError, ValueError) as exc:
        flash(str(exc), 'danger')
    return redirect(f'/projects/{project_id}')


@main.route('/projects/<int:project_id>/generate/<document_code>', methods=['POST'])
def generate_single_document(project_id, document_code):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    try:
        generate_document(project, document_code)
        flash(f'Sinh lại tài liệu {document_code} thành công.', 'success')
    except (FileNotFoundError, ValueError) as exc:
        flash(str(exc), 'danger')
    return redirect(f'/projects/{project_id}')


@main.route('/projects/<int:project_id>/history')
def project_history(project_id):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    history = get_project_history(project_id)
    return render_template('web/history.html', project=project, history=history)


@main.route('/projects/<int:project_id>/versions/<document_code>')
def document_versions(project_id, document_code):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    versions = get_document_versions(project_id, document_code)
    return render_template('web/versions.html', project=project, document_code=document_code, versions=versions)


@main.route('/projects/<int:project_id>/download/<document_code>/<int:version>')
def download_document(project_id, document_code, version):
    conn = get_db_connection()
    row = conn.execute(
        'SELECT file_path FROM generated_documents WHERE project_id = ? AND document_code = ? AND version = ?',
        (project_id, document_code, version)
    ).fetchone()
    conn.close()
    if row is None:
        return redirect('/')
    filepath = row['file_path']
    return send_file(filepath, as_attachment=True, download_name=Path(filepath).name)


@main.route('/config')
def config_page():
    project_types = load_project_types()
    selected_type = request.args.get('project_type', DEFAULT_PROJECT_TYPE)
    if selected_type not in project_types:
        selected_type = DEFAULT_PROJECT_TYPE
    field_mapping = load_field_mapping(selected_type)
    documents = load_document_mapping(selected_type)
    return render_template(
        'web/config.html', field_mapping=field_mapping, documents=documents,
        project_types=project_types, selected_project_type=selected_type,
    )


@main.route('/api/projects/<int:project_id>/export')
def export_project_json(project_id):
    project = get_project(project_id)
    if project is None:
        return jsonify({'error': 'Project not found'}), 404
    payload = {
        'project': {
            'id': project['id'],
            'project_code': project['project_code'],
            'project_name': project['project_name'],
            'project_type': project['project_type'],
            'data': project['data'],
            'created_at': project['created_at'],
            'updated_at': project['updated_at'],
        },
        'history': get_project_history(project_id),
        'documents': {
            code: get_document_versions(project_id, code)
            for code in load_document_mapping(project['project_type']).keys()
        },
    }
    return jsonify(payload)


@main.route('/projects/<int:project_id>/documents/<document_code>/status', methods=['POST'])
def update_document_status_route(project_id, document_code):
    project = get_project(project_id)
    if project is None:
        return redirect('/')
    status = request.form.get('status')
    try:
        update_document_status(project_id, document_code, status)
        flash(f'Cập nhật trạng thái {document_code} thành công.', 'success')
    except ValueError as exc:
        flash(str(exc), 'danger')
    return redirect(f'/projects/{project_id}')


def _extract_docx_preview(file_storage):
    if file_storage is None or not getattr(file_storage, 'filename', None):
        return ''
    temp_name = f'template_preview_{uuid.uuid4().hex}.docx'
    temp_path = Path('/tmp') / temp_name
    file_storage.save(temp_path)
    try:
        doc = Document(str(temp_path))
        text = '\n'.join(p.text.strip() for p in doc.paragraphs if p.text.strip())
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
    return text[:4000]


@main.route('/templates/manage', methods=['GET', 'POST'])
def template_management():
    project_types = load_project_types()
    selected_type = request.args.get(
        'project_type', request.form.get('project_type', DEFAULT_PROJECT_TYPE)
    )
    if selected_type not in project_types:
        selected_type = DEFAULT_PROJECT_TYPE
    documents = load_document_mapping(selected_type)
    preview_text = None
    if request.method == 'POST':
        action = request.form.get('action', 'upload_template')
        if action == 'add_project_type':
            type_code = request.form.get('type_code', '').strip()
            type_name = request.form.get('type_name', '').strip()
            if not re.fullmatch(r'[a-z][a-z0-9_]*', type_code):
                flash('Mã loại hồ sơ phải bắt đầu bằng chữ thường và chỉ gồm chữ thường, số hoặc dấu gạch dưới.', 'danger')
                return redirect('/templates/manage')
            if not type_name:
                flash('Tên loại hồ sơ không được để trống.', 'danger')
                return redirect('/templates/manage')
            if type_code in project_types:
                flash('Mã loại hồ sơ đã tồn tại.', 'danger')
                return redirect('/templates/manage')
            type_config_dir = project_type_config_dir(type_code)
            type_template_dir = project_type_template_dir(type_code)
            try:
                type_config_dir.mkdir(parents=True, exist_ok=True)
                type_template_dir.mkdir(parents=True, exist_ok=True)
                with open(type_config_dir / 'field_mapping.json', 'w', encoding='utf-8') as fh:
                    json.dump(
                        load_field_mapping(DEFAULT_PROJECT_TYPE), fh,
                        ensure_ascii=False, indent=2
                    )
                with open(type_config_dir / 'documents.json', 'w', encoding='utf-8') as fh:
                    json.dump({}, fh, ensure_ascii=False, indent=2)
            except OSError as exc:
                flash(f'Không thể tạo thư mục cấu hình loại hồ sơ: {exc}', 'danger')
                return redirect('/templates/manage')
            project_types[type_code] = type_name
            try:
                with open(PROJECT_TYPES_PATH, 'w', encoding='utf-8') as fh:
                    json.dump(project_types, fh, ensure_ascii=False, indent=2)
            except OSError as exc:
                flash(f'Không thể lưu loại hồ sơ: {exc}', 'danger')
                return redirect('/templates/manage')
            flash('Đã thêm loại hồ sơ. Hãy tải lên và gán các mẫu Word cho loại mới.', 'success')
            return redirect('/templates/manage')
        if action == 'save_json':
            raw_json = request.form.get('json_config', '')
            try:
                parsed = json.loads(raw_json)
                if not isinstance(parsed, dict):
                    raise ValueError('Cấu hình phải là JSON object.')
                with open(project_type_config_dir(selected_type) / 'documents.json', 'w', encoding='utf-8') as fh:
                    json.dump(parsed, fh, ensure_ascii=False, indent=2)
                flash(f'Đã cập nhật config/{selected_type}/documents.json.', 'success')
            except (ValueError, OSError) as exc:
                flash(f'Lỗi JSON: {exc}', 'danger')
            return redirect(f'/templates/manage?project_type={selected_type}')

        file = request.files.get('template_file')
        document_code = request.form.get('document_code', '').strip()
        name = request.form.get('name', '').strip()
        if action == 'preview_template':
            if not file or not file.filename:
                flash('Vui lòng chọn file DOCX để xem trước.', 'danger')
                return redirect('/templates/manage')
            preview_text = _extract_docx_preview(file)
            if not preview_text:
                flash('File DOCX không có nội dung văn bản để xem trước.', 'warning')
            return render_template(
                'web/template_manage.html', documents=documents,
                project_types=project_types, default_project_type=DEFAULT_PROJECT_TYPE,
                selected_project_type=selected_type,
                preview_text=preview_text
            )

        if not file or not file.filename:
            flash('Vui lòng chọn file DOCX.', 'danger')
            return redirect('/templates/manage')
        if not document_code:
            document_code = Path(file.filename).stem[:10]
        if not document_code:
            flash('Mã tài liệu không hợp lệ.', 'danger')
            return redirect('/templates/manage')
        filename = Path(file.filename).name
        if not filename.lower().endswith('.docx'):
            flash('Chỉ hỗ trợ mẫu Word định dạng DOCX.', 'danger')
            return redirect(f'/templates/manage?project_type={selected_type}')
        template_dir = project_type_template_dir(selected_type)
        template_dir.mkdir(parents=True, exist_ok=True)
        target = template_dir / filename
        file.save(target)
        config = documents.copy()
        config[document_code] = {
            'name': name or filename,
            'template': filename,
            'fields': list(request.form.getlist('fields') or []),
            'enabled': True,
            'project_type': selected_type,
        }
        with open(project_type_config_dir(selected_type) / 'documents.json', 'w', encoding='utf-8') as fh:
            json.dump(config, fh, ensure_ascii=False, indent=2)
        flash('Tải lên mẫu Word thành công.', 'success')
        return redirect(f'/templates/manage?project_type={selected_type}')
    return render_template(
        'web/template_manage.html', documents=documents,
        project_types=project_types, default_project_type=DEFAULT_PROJECT_TYPE,
        selected_project_type=selected_type,
        preview_text=preview_text
    )
