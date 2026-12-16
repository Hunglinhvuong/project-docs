from pathlib import Path
import re

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / 'instance'
DB_PATH = INSTANCE_DIR / 'app.sqlite3'
CONFIG_DIR = BASE_DIR / 'config'
LEGACY_FIELD_MAPPING_PATH = CONFIG_DIR / 'field_mapping.json'
LEGACY_DOCUMENTS_PATH = CONFIG_DIR / 'documents.json'
PROJECT_TYPES_PATH = CONFIG_DIR / 'project_types.json'
DEFAULT_PROJECT_TYPE = 'fiber_investment'
TEMPLATE_DIR = BASE_DIR / 'templates_word'
DEFAULT_TYPE_CONFIG_DIR = CONFIG_DIR / DEFAULT_PROJECT_TYPE
FIELD_MAPPING_PATH = DEFAULT_TYPE_CONFIG_DIR / 'field_mapping.json'
DOCUMENTS_PATH = DEFAULT_TYPE_CONFIG_DIR / 'documents.json'
STORAGE_DIR = BASE_DIR / 'storage' / 'projects'


def project_type_config_dir(project_type):
    if not re.fullmatch(r'[a-z][a-z0-9_]*', project_type or ''):
        raise ValueError(f'Mã loại hồ sơ không hợp lệ: {project_type}')
    return CONFIG_DIR / project_type


def project_type_template_dir(project_type):
    if not re.fullmatch(r'[a-z][a-z0-9_]*', project_type or ''):
        raise ValueError(f'Mã loại hồ sơ không hợp lệ: {project_type}')
    return TEMPLATE_DIR / project_type


APP_SECRET_KEY = 'project-docs-development-key'
