import io
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from docx import Document

from app import create_app
from database.db import initialize_database
from services.document_service import document_status, generate_all_documents, generate_document
from services.project_service import create_project, get_project, get_project_by_code, update_project
from services.template_service import (
    document_project_type,
    load_document_mapping,
    load_field_mapping,
)

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BASE_DIR / 'instance' / 'app.sqlite3'
STORAGE_DIR = BASE_DIR / 'storage' / 'projects'


@pytest.fixture(autouse=True)
def reset_state(tmp_path, monkeypatch):
    test_db_path = tmp_path / 'app.sqlite3'
    test_storage_dir = tmp_path / 'storage' / 'projects'
    monkeypatch.setattr('database.db.DB_PATH', test_db_path)
    monkeypatch.setattr('services.document_service.STORAGE_DIR', test_storage_dir)
    monkeypatch.setattr(sys.modules[__name__], 'DB_PATH', test_db_path)
    monkeypatch.setattr(sys.modules[__name__], 'STORAGE_DIR', test_storage_dir)
    initialize_database()
    yield


def build_project_payload(**overrides):
    data = {
        'project_code': 'DA001',
        'project_name': 'Test project',
        'ten_du_an': 'Test project',
        'quy_mo': '22 tuyến',
        'patkt_date': '2026-07-06',
        'patkt_date_pd': '2026-07-10',
        'nv_date': '2026-07-12',
        'nv_date_pd': '2026-07-14',
    }
    data.update(overrides)
    return data


def test_project_form_has_short_and_full_name_fields():
    app = create_app()
    with app.test_client() as client:
        response = client.get('/projects/new')
        assert response.status_code == 200
        html = response.get_data(as_text=True)
        assert 'Tên viết tắt dự án (không dấu)' in html
        assert 'Tên dự án đầy đủ' in html
        assert 'name="project_type"' in html


def test_app_uses_secret_key_from_environment(monkeypatch):
    monkeypatch.setenv('APP_SECRET_KEY', 'test-secret-from-environment')

    app = create_app()

    assert app.config['SECRET_KEY'] == 'test-secret-from-environment'


def test_initialize_database_migrates_legacy_projects():
    from database import db

    db.DB_PATH.unlink()
    conn = sqlite3.connect(db.DB_PATH)
    conn.execute(
        '''
        CREATE TABLE projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_code TEXT NOT NULL UNIQUE,
            project_name TEXT NOT NULL,
            data_json TEXT NOT NULL DEFAULT '{}',
            schema_version INTEGER NOT NULL DEFAULT 1,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        '''
    )
    conn.execute(
        'INSERT INTO projects (project_code, project_name, data_json) VALUES (?, ?, ?)',
        ('OLD001', 'legacy', '{"ten_du_an":"Dự án cũ"}')
    )
    conn.commit()
    conn.close()

    initialize_database()

    conn = db.get_db_connection()
    project = conn.execute(
        'SELECT project_type, data_json FROM projects WHERE project_code = ?',
        ('OLD001',)
    ).fetchone()
    conn.close()
    assert project['project_type'] == 'fiber_investment'
    assert json.loads(project['data_json'])['ten_du_an'] == 'Dự án cũ'


def test_create_project_and_generate_all_documents():
    project = create_project(build_project_payload())
    generated = generate_all_documents(project)

    expected_codes = [
        code for code, config in load_document_mapping().items()
        if config.get('enabled', True) and document_project_type(config) == project['project_type']
    ]
    assert [item['document_code'] for item in generated] == expected_codes
    assert any(p.name.startswith('a07. TTr-PD_PATKTuyen_testproject_') and 'v001' in p.name for p in (STORAGE_DIR / 'DA001' / 'a07').glob('*.docx'))
    assert any(p.name.startswith('a21.NhiemVuThietKeKhaoSat_testproject_') and 'v001' in p.name for p in (STORAGE_DIR / 'DA001' / 'a21').glob('*.docx'))
    assert any(p.name.startswith('a22. TTrPD-NhiemVuThietKeKhaoSat_testproject_') and 'v001' in p.name for p in (STORAGE_DIR / 'DA001' / 'a22').glob('*.docx'))
    assert any(p.name.startswith('a23.Ttr-ThamDinhPheDuyetDuToanKeHoachThauTuVan_testproject_') and 'v001' in p.name for p in (STORAGE_DIR / 'DA001' / 'a23').glob('*.docx'))


def test_project_type_uses_only_its_template_set(tmp_path, monkeypatch):
    import config
    import services.template_service as template_service
    from services.template_service import get_document_template_path, load_field_mapping

    original_documents = load_document_mapping()
    original_fields = load_field_mapping()
    original_template = get_document_template_path('a07')
    config_dir = tmp_path / 'config'
    template_dir = tmp_path / 'templates_word'
    fiber_config_dir = config_dir / 'fiber_investment'
    equipment_config_dir = config_dir / 'equipment_purchase'
    fiber_template_dir = template_dir / 'fiber_investment'
    equipment_template_dir = template_dir / 'equipment_purchase'
    for directory in (fiber_config_dir, equipment_config_dir, fiber_template_dir, equipment_template_dir):
        directory.mkdir(parents=True)

    (fiber_config_dir / 'documents.json').write_text(
        json.dumps(original_documents), encoding='utf-8'
    )
    (fiber_config_dir / 'field_mapping.json').write_text(
        json.dumps(original_fields), encoding='utf-8'
    )
    (fiber_template_dir / original_template.name).write_bytes(original_template.read_bytes())
    equipment_documents = {'a07': {**original_documents['a07'], 'project_type': 'equipment_purchase'}}
    (equipment_config_dir / 'documents.json').write_text(
        json.dumps(equipment_documents), encoding='utf-8'
    )
    (equipment_config_dir / 'field_mapping.json').write_text(
        json.dumps(original_fields), encoding='utf-8'
    )
    (equipment_template_dir / original_template.name).write_bytes(original_template.read_bytes())
    types_path = config_dir / 'project_types.json'
    types_path.write_text(json.dumps({
        'fiber_investment': 'Dự án đầu tư cáp quang',
        'equipment_purchase': 'Mua sắm thiết bị',
    }), encoding='utf-8')
    monkeypatch.setattr(config, 'CONFIG_DIR', config_dir)
    monkeypatch.setattr(config, 'TEMPLATE_DIR', template_dir)
    monkeypatch.setattr(template_service, 'PROJECT_TYPES_PATH', types_path)

    project = create_project(build_project_payload(project_type='equipment_purchase'))
    generated = generate_all_documents(project)

    assert project['project_type'] == 'equipment_purchase'
    assert [item['document_code'] for item in generated] == ['a07']
    with pytest.raises(ValueError, match='không thuộc loại hồ sơ'):
        generate_document(project, 'a21')


def test_invalid_project_type_is_rejected():
    with pytest.raises(ValueError, match='Loại hồ sơ không hợp lệ'):
        create_project(build_project_payload(project_type='unknown_type'))


def test_template_management_can_add_project_type(tmp_path, monkeypatch):
    import config
    import routes.project_routes as project_routes
    import services.template_service as template_service

    config_dir = tmp_path / 'config'
    fiber_config_dir = config_dir / 'fiber_investment'
    fiber_config_dir.mkdir(parents=True)
    (fiber_config_dir / 'field_mapping.json').write_text(json.dumps({
        'ten_du_an': {'label': 'Tên dự án', 'type': 'text', 'required': True},
    }), encoding='utf-8')
    (fiber_config_dir / 'documents.json').write_text('{}', encoding='utf-8')
    project_types_path = config_dir / 'project_types.json'
    project_types_path.write_text(json.dumps({
        'fiber_investment': 'Dự án đầu tư cáp quang',
    }), encoding='utf-8')
    monkeypatch.setattr(config, 'CONFIG_DIR', config_dir)
    monkeypatch.setattr(config, 'TEMPLATE_DIR', tmp_path / 'templates_word')
    monkeypatch.setattr(project_routes, 'PROJECT_TYPES_PATH', project_types_path)
    monkeypatch.setattr(template_service, 'PROJECT_TYPES_PATH', project_types_path)

    app = create_app()
    with app.test_client() as client:
        response = client.post('/templates/manage', data={
            'action': 'add_project_type',
            'type_code': 'equipment_purchase',
            'type_name': 'Mua sắm thiết bị',
        })
    assert response.status_code == 302
    assert json.loads(project_types_path.read_text(encoding='utf-8'))[
        'equipment_purchase'
    ] == 'Mua sắm thiết bị'
    assert (config_dir / 'equipment_purchase' / 'field_mapping.json').exists()
    assert json.loads(
        (config_dir / 'equipment_purchase' / 'documents.json').read_text(encoding='utf-8')
    ) == {}


def test_template_upload_is_saved_under_selected_project_type(tmp_path, monkeypatch):
    import config
    import routes.project_routes as project_routes
    import services.template_service as template_service
    from services.template_service import get_document_template_path

    original_template_bytes = get_document_template_path('a07').read_bytes()
    config_dir = tmp_path / 'config'
    type_config_dir = config_dir / 'fiber_investment'
    type_config_dir.mkdir(parents=True)
    (type_config_dir / 'field_mapping.json').write_text(
        json.dumps(load_field_mapping()), encoding='utf-8'
    )
    (type_config_dir / 'documents.json').write_text('{}', encoding='utf-8')
    project_types_path = config_dir / 'project_types.json'
    project_types_path.write_text(json.dumps({
        'fiber_investment': 'Dự án đầu tư cáp quang',
    }), encoding='utf-8')
    template_dir = tmp_path / 'templates_word'
    monkeypatch.setattr(config, 'CONFIG_DIR', config_dir)
    monkeypatch.setattr(config, 'TEMPLATE_DIR', template_dir)
    monkeypatch.setattr(project_routes, 'PROJECT_TYPES_PATH', project_types_path)
    monkeypatch.setattr(template_service, 'PROJECT_TYPES_PATH', project_types_path)

    app = create_app()
    with app.test_client() as client:
        response = client.post('/templates/manage', data={
            'action': 'upload_template',
            'project_type': 'fiber_investment',
            'document_code': 'sample',
            'name': 'Sample Word',
            'template_file': (io.BytesIO(original_template_bytes), 'sample.docx'),
        }, content_type='multipart/form-data')

    assert response.status_code == 302
    assert (template_dir / 'fiber_investment' / 'sample.docx').read_bytes() == original_template_bytes
    saved_documents = json.loads(
        (type_config_dir / 'documents.json').read_text(encoding='utf-8')
    )
    assert saved_documents['sample']['template'] == 'sample.docx'
    assert saved_documents['sample']['project_type'] == 'fiber_investment'


def test_rendered_document_contains_expected_values():
    project = create_project(build_project_payload())
    generate_all_documents(project)

    path = next((STORAGE_DIR / 'DA001' / 'a22').glob('a22.*_testproject_v*.docx'))
    doc = Document(str(path))
    all_text = '\n'.join(p.text for p in doc.paragraphs)
    assert 'Test project' in all_text
    assert 'ngày 10 tháng 07 năm 2026' in all_text
    assert 'ngày 12 tháng 07 năm 2026' in all_text


def test_update_nv_date_marks_only_a22_and_a23_stale():
    project = create_project(build_project_payload())
    project = get_project(project['id'])
    generate_all_documents(project)

    updated = update_project(project['id'], {'nv_date': '2026-08-20'})

    assert document_status(updated, 'a07')['status'] == 'synced'
    assert document_status(updated, 'a21')['status'] == 'synced'
    assert document_status(updated, 'a22')['status'] == 'stale'
    assert document_status(updated, 'a23')['status'] == 'stale'


def test_update_quy_mo_marks_all_documents_stale():
    project = create_project(build_project_payload())
    project = get_project(project['id'])
    generate_all_documents(project)

    updated = update_project(project['id'], {'quy_mo': '30 tuyến'})

    for code in ['a07', 'a21', 'a22', 'a23']:
        assert document_status(updated, code)['status'] == 'stale'


def test_currency_formats_are_generated_for_word():
    project = create_project(build_project_payload(tvtk_full='16200000'))
    context = project['data']
    assert context['tvtk_full'] == '16200000'

    from services.validation_service import render_project_context
    rendered = render_project_context(context, {
        'tvtk_full': {'type': 'currency', 'format': 'vi-VN'}
    }, ['tvtk_full'])
    assert rendered['tvtk_full'] == '16.200.000'
    assert rendered['tvtk_full_number_legal'] == '16.200.000 đồng'
    assert 'mười sáu triệu' in rendered['tvtk_full_words'].lower()
    assert 'Mười sáu triệu' in rendered['tvtk_full_words_legal']
    assert '16.200.000 đồng' in rendered['tvtk_full_full_legal']


def test_invalid_date_is_rejected():
    with pytest.raises(ValueError):
        create_project(build_project_payload(nv_date='not-a-date'))


def test_document_versioning_keeps_history():
    project = create_project(build_project_payload())
    project = get_project(project['id'])
    generate_document(project, 'a07')
    generate_document(project, 'a07')

    a07_files = sorted((STORAGE_DIR / 'DA001' / 'a07').glob('a07.*_testproject_v*.docx'))
    assert len(a07_files) == 2
    assert a07_files[0].name.startswith('a07. TTr-PD_PATKTuyen_testproject_')
    assert 'v001' in a07_files[0].name
    assert a07_files[1].name.startswith('a07. TTr-PD_PATKTuyen_testproject_')
    assert 'v002' in a07_files[1].name


def test_download_uses_full_template_name_for_filename():
    app = create_app()
    project = create_project(build_project_payload())
    generated = generate_document(project, 'a07')
    expected_filename = Path(generated['path']).name

    with app.test_client() as client:
        response = client.get(f'/projects/{project["id"]}/download/a07/1')

    assert response.status_code == 200
    assert expected_filename in response.headers['Content-Disposition']


def test_export_json_api_and_status_update_work():
    app = create_app()
    project = create_project(build_project_payload())
    generate_all_documents(project)

    with app.test_client() as client:
        export_response = client.get(f'/api/projects/{project["id"]}/export')
        assert export_response.status_code == 200
        export_data = export_response.get_json()
        assert export_data['project']['project_code'] == 'DA001'

        update_response = client.post(f'/projects/{project["id"]}/documents/a07/status', data={'status': 'issued'})
        assert update_response.status_code == 302

        template_response = client.get('/templates/manage')
        assert template_response.status_code == 200


def test_import_projects_from_csv_updates_duplicate_codes():
    app = create_app()
    csv_content = (
        'project_code,project_name,ten_du_an,quy_mo\n'
        'DA101,Project 101,Dự án 101,10 tuyến\n'
        'DA101,Project duplicate,Dự án trùng,20 tuyến\n'
        'DA102,,Dự án 102,30 tuyến\n'
    )

    with app.test_client() as client:
        response = client.post(
            '/projects/import',
            data={'import_file': (io.BytesIO(csv_content.encode('utf-8')), 'projects.csv')},
            content_type='multipart/form-data',
        )

    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'tạo mới 1 dự án, cập nhật 1 dự án' in html
    assert 'Mã dự án và tên viết tắt dự án không được để trống.' in html
    updated = get_project_by_code('DA101')
    assert updated['project_name'] == 'projectduplicate'
    assert updated['data']['ten_du_an'] == 'Dự án trùng'
    assert updated['data']['quy_mo'] == '20 tuyến'
    assert get_project_by_code('DA102') is None


def test_import_updates_existing_project_and_keeps_unprovided_fields():
    app = create_app()
    existing = create_project(build_project_payload(project_code='DA150', quy_mo='10 tuyến'))
    csv_content = 'project_code,project_name,quy_mo\nDA150,Updated Project,25 tuyến\n'

    with app.test_client() as client:
        response = client.post(
            '/projects/import',
            data={'import_file': (io.BytesIO(csv_content.encode('utf-8')), 'update.csv')},
            content_type='multipart/form-data',
        )

    html = response.get_data(as_text=True)
    updated = get_project_by_code('DA150')
    assert response.status_code == 200
    assert 'tạo mới 0 dự án, cập nhật 1 dự án' in html
    assert updated['id'] == existing['id']
    assert updated['project_name'] == 'updatedproject'
    assert updated['data']['quy_mo'] == '25 tuyến'
    assert updated['data']['ten_du_an'] == 'Test project'


def test_import_projects_from_application_export_json():
    app = create_app()
    exported_project = {
        'project': {
            'project_code': 'DA201',
            'project_name': 'Project 201',
            'data': {'ten_du_an': 'Dự án 201', 'quy_mo': '15 tuyến'},
        },
        'history': [],
        'documents': {},
    }

    with app.test_client() as client:
        response = client.post(
            '/projects/import',
            data={
                'import_file': (
                    io.BytesIO(json.dumps(exported_project, ensure_ascii=False).encode('utf-8')),
                    'project.json',
                )
            },
            content_type='multipart/form-data',
        )

    assert response.status_code == 200
    assert 'tạo mới 1 dự án, cập nhật 0 dự án' in response.get_data(as_text=True)
    imported = get_project_by_code('DA201')
    assert imported['data']['ten_du_an'] == 'Dự án 201'
    assert imported['data']['quy_mo'] == '15 tuyến'
