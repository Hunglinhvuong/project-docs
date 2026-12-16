import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from num2words import num2words


def _parse_iso_date(value):
    if value in (None, ''):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if not isinstance(value, str):
        raise ValueError('Ngày phải là chuỗi ISO YYYY-MM-DD hoặc định dạng Việt Nam.')
    value = value.strip()
    if not value:
        return None
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(value, fmt).strftime('%Y-%m-%d')
        except ValueError:
            pass
    raise ValueError(f'Ngày không hợp lệ: {value}')


def _format_vn_long(value):
    if value in (None, ''):
        return ''
    try:
        dt = datetime.strptime(str(value), '%Y-%m-%d')
    except ValueError:
        try:
            dt = datetime.strptime(str(value), '%d/%m/%Y')
        except ValueError:
            return str(value)
    return f'ngày {dt.day:02d} tháng {dt.month:02d} năm {dt.year}'


def _parse_currency(value):
    if value in (None, ''):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip()
    if not text:
        return None
    if text.startswith('(') and text.endswith(')'):
        text = '-' + text[1:-1]
    text = text.replace(' ', '')
    text = text.replace('.', '').replace(',', '.')
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f'Giá trị tiền không hợp lệ: {value}') from exc


def _format_currency_vn(value):
    parsed = _parse_currency(value)
    if parsed is None:
        return ''
    numeric = parsed.quantize(Decimal('1'))
    return format(numeric, ',').replace(',', '.')


def _format_currency_words(value):
    parsed = _parse_currency(value)
    if parsed is None:
        return ''
    words = num2words(int(parsed), lang='vi').strip()
    if words.lower().endswith(' đồng'):
        return words
    return f'{words} đồng'


def _format_currency_words_legal(value):
    words = _format_currency_words(value)
    if not words:
        return ''
    return words[0].upper() + words[1:]


def _format_currency_number_legal(value):
    number = _format_currency_vn(value)
    if not number:
        return ''
    return f'{number} đồng'


def validate_project_payload(payload, field_mapping):
    clean = {}
    for field_name, definition in field_mapping.items():
        if field_name not in payload:
            if definition.get('required'):
                raise ValueError(f'Trường bắt buộc thiếu: {field_name}')
            clean[field_name] = ''
            continue

        raw_value = payload.get(field_name, '')
        if raw_value is None:
            raw_value = ''
        value = str(raw_value).strip()

        if definition['type'] == 'date':
            if value == '':
                if definition.get('required'):
                    raise ValueError(f'Trường ngày bắt buộc không được trống: {field_name}')
                clean[field_name] = ''
                continue
            clean[field_name] = _parse_iso_date(value)
        elif definition['type'] == 'currency':
            if value == '':
                if definition.get('required'):
                    raise ValueError(f'Trường tiền bắt buộc không được trống: {field_name}')
                clean[field_name] = ''
            else:
                clean[field_name] = str(_parse_currency(value))
        else:
            if value == '':
                if definition.get('required'):
                    raise ValueError(f'Trường bắt buộc không được trống: {field_name}')
                clean[field_name] = ''
            else:
                clean[field_name] = value

    return clean


def render_project_context(data, field_mapping, document_fields=None):
    subset = data or {}
    if document_fields is not None:
        subset = {field: subset.get(field, '') for field in document_fields}
    context = {}
    for field_name, value in subset.items():
        definition = field_mapping.get(field_name, {'type': 'text', 'format': 'plain'})
        if value in (None, ''):
            context[field_name] = ''
            context[f'{field_name}_display'] = ''
            context[f'{field_name}_words'] = ''
            continue
        if definition.get('type') == 'date':
            context[field_name] = _format_vn_long(value)
            context[f'{field_name}_display'] = _format_vn_long(value)
            context[f'{field_name}_words'] = _format_vn_long(value)
        elif definition.get('type') == 'currency':
            number_value = _format_currency_vn(value)
            words_value = _format_currency_words(value)
            legal_number = _format_currency_number_legal(value)
            legal_words = _format_currency_words_legal(value)
            context[field_name] = number_value
            context[f'{field_name}_display'] = number_value
            context[f'{field_name}_words'] = words_value
            context[f'{field_name}_number_legal'] = legal_number
            context[f'{field_name}_words_legal'] = legal_words
            context[f'{field_name}_full'] = f'{number_value} ({words_value})'
            context[f'{field_name}_full_legal'] = f'{legal_number} ({legal_words})'
        else:
            context[field_name] = str(value)
            context[f'{field_name}_display'] = str(value)
            context[f'{field_name}_words'] = str(value)
    return context


def project_changed_fields(old_data, new_data):
    all_keys = sorted(set((old_data or {}).keys()) | set((new_data or {}).keys()))
    changes = []
    for key in all_keys:
        if (old_data or {}).get(key) != (new_data or {}).get(key):
            changes.append(key)
    return changes


def data_hash_for_fields(data_subset):
    normalized = json.dumps(data_subset, sort_keys=True, ensure_ascii=False)
    import hashlib
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()
