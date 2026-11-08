"""Small multipart parser that never spools PDF bytes to disk."""
from python_multipart import MultipartParser
from python_multipart.multipart import parse_options_header

from app.domain.errors import UploadRejected


def parse_upload(content_type: str, body: bytes, max_bytes: int) -> tuple[bytes, dict[str, str]]:
    mime, options = parse_options_header(content_type)
    boundary = options.get(b'boundary')
    if mime != b'multipart/form-data' or not boundary or len(boundary) > 200:
        raise UploadRejected('invalid_file', 415)
    fields, files = {}, []
    part = {}
    ended = False

    def begin():
        part.clear()
        part.update(headers={}, name=bytearray(), header=bytearray(), data=bytearray())

    def header_field(data, start, end):
        part['name'].extend(data[start:end])

    def header_value(data, start, end):
        part['header'].extend(data[start:end])
        if len(part['header']) > 4096:
            raise UploadRejected('validation_error')

    def header_end():
        part['headers'][bytes(part['name']).lower()] = bytes(part['header'])
        part['name'].clear()
        part['header'].clear()

    def data_received(data, start, end):
        part['data'].extend(data[start:end])
        if len(part['data']) > max_bytes:
            raise UploadRejected('file_too_large', 413)

    def part_end():
        _, disposition = parse_options_header(part['headers'].get(b'content-disposition', b''))
        name = disposition.get(b'name', b'').decode('utf-8')
        if name == 'file' and b'filename' in disposition:
            mime = part['headers'].get(b'content-type', b'application/octet-stream').lower()
            if files or mime not in (b'application/pdf', b'application/octet-stream'):
                raise UploadRejected('invalid_file', 415)
            files.append(bytes(part['data']))
        elif name in ('output_language', 'receipt_date') and name not in fields and b'filename' not in disposition:
            if len(part['data']) > 64:
                raise UploadRejected('validation_error')
            fields[name] = part['data'].decode('utf-8')
        else:
            raise UploadRejected('validation_error')

    def finish():
        nonlocal ended
        ended = True

    try:
        parser = MultipartParser(boundary, {
            'on_part_begin': begin, 'on_header_field': header_field, 'on_header_value': header_value,
            'on_header_end': header_end, 'on_part_data': data_received, 'on_part_end': part_end, 'on_end': finish,
        }, max_size=max_bytes + 65536)
        parser.write(body)
        parser.finalize()
        if not ended or len(files) != 1 or not files[0]:
            raise UploadRejected('invalid_file', 400)
        return files[0], fields
    except UploadRejected:
        raise
    except Exception:
        raise UploadRejected('invalid_file', 400) from None
