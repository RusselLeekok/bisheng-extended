from pathlib import Path
import tempfile

import bisheng_langchain.gpts.tools.code_interpreter.base_executor as base_executor_module
from bisheng_langchain.gpts.tools.code_interpreter.base_executor import BaseExecutor
from bisheng_langchain.gpts.tools.code_interpreter.local_executor import LocalExecutor


class DummyExecutor(BaseExecutor):
    def run(self, code: str):
        return code


def test_clear_minio_share_host_returns_frontend_proxy_path():
    executor = DummyExecutor(
        minio={
            'endpoint': 'minio:9000',
            'sharepoint': 'minio:9000',
            'access_key': 'minioadmin',
            'secret_key': 'minioadmin',
        }
    )
    signed_url = (
        'http://minio:9000/tmp-dir/report.md'
        '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-SignedHeaders=host'
    )

    assert executor.clear_minio_share_host(signed_url) == (
        '/tmp-dir/report.md'
        '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-SignedHeaders=host'
    )


def test_clear_minio_share_host_strips_any_signed_host():
    executor = DummyExecutor(
        minio={
            'endpoint': 'minio:9000',
            'sharepoint': '120.26.245.160:9100',
            'access_key': 'minioadmin',
            'secret_key': 'minioadmin',
        }
    )
    signed_url = (
        'http://120.26.245.160:9100/tmp-dir/report.md'
        '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=abc'
    )

    assert executor.clear_minio_share_host(signed_url) == (
        '/tmp-dir/report.md'
        '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=abc'
    )


def test_upload_minio_signs_proxy_url_with_internal_endpoint(monkeypatch, tmp_path):
    endpoints = []
    uploaded = []

    class FakeMinio:
        def __init__(self, endpoint, **kwargs):
            self.endpoint = endpoint
            endpoints.append(endpoint)

        def fput_object(self, **kwargs):
            uploaded.append(kwargs)
            return None

        def presigned_get_object(self, **kwargs):
            return (
                f'http://{self.endpoint}/tmp-dir/report.md'
                '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=abc'
            )

    monkeypatch.setattr(base_executor_module, 'Minio', FakeMinio)
    output_file = tmp_path / 'report.md'
    output_file.write_text('# 中文标题', encoding='utf-8')

    executor = DummyExecutor(
        minio={
            'endpoint': 'minio:9000',
            'sharepoint': '120.26.245.160:9100',
            'access_key': 'minioadmin',
            'secret_key': 'minioadmin',
        }
    )

    assert executor.upload_minio('report.md', str(output_file)) == (
        '/tmp-dir/report.md'
        '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=abc'
    )
    assert endpoints == ['minio:9000']
    assert uploaded[0]['content_type'] == 'text/markdown; charset=utf-8'


def test_guess_content_type_marks_utf8_text(tmp_path):
    markdown_file = tmp_path / 'report.md'
    json_file = tmp_path / 'data.json'
    image_file = tmp_path / 'chart.png'

    assert DummyExecutor._guess_content_type(markdown_file) == 'text/markdown; charset=utf-8'
    assert DummyExecutor._guess_content_type(json_file) == 'application/json; charset=utf-8'
    assert DummyExecutor._guess_content_type(image_file) == 'image/png'


def test_build_image_markdown_list_accepts_relative_minio_paths():
    file_list = [
        '/tmp-dir/chart.png?X-Amz-Signature=abc',
        '/tmp-dir/report.md?X-Amz-Signature=def',
    ]

    assert DummyExecutor.build_image_markdown_list(file_list) == [
        '![generated image 1](/tmp-dir/chart.png?X-Amz-Signature=abc)'
    ]


def test_local_executor_defaults_text_open_to_utf8():
    with tempfile.TemporaryDirectory() as temp_dir:
        exit_code, logs, _ = LocalExecutor.execute_code(
            'with open("output/report.md", "w") as f:\n'
            '    f.write("# 中文标题")\n',
            work_dir=temp_dir,
            lang='python',
        )

        assert exit_code == 0, logs
        assert (Path(temp_dir) / 'output' / 'report.md').read_bytes() == '# 中文标题'.encode('utf-8')


def test_local_executor_defaults_path_open_to_utf8():
    with tempfile.TemporaryDirectory() as temp_dir:
        exit_code, logs, _ = LocalExecutor.execute_code(
            'from pathlib import Path\n'
            'Path("output/report.md").open("w").write("# 中文标题")\n',
            work_dir=temp_dir,
            lang='python',
        )

        assert exit_code == 0, logs
        assert (Path(temp_dir) / 'output' / 'report.md').read_bytes() == '# 中文标题'.encode('utf-8')
