from pathlib import Path
import tempfile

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
