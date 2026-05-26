import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from hashlib import md5
from os import DirEntry
from pathlib import Path
from typing import List, Tuple, Optional, Any

import matplotlib
import matplotlib.font_manager as font_manager
from loguru import logger

from bisheng_langchain.gpts.tools.code_interpreter.base_executor import BaseExecutor

CODE_BLOCK_PATTERN = r"```(\w*)\n(.*?)\n```"
DEFAULT_TIMEOUT = 600
WIN32 = sys.platform == 'win32'
PATH_SEPARATOR = WIN32 and '\\' or '/'
WORKING_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'extensions')
TIMEOUT_MSG = 'Timeout'
UNKNOWN = "unknown"
UPLOAD_ERROR_EXIT_CODE = 2

LOCAL_DESCRIPTION = """Evaluates Python code in the native environment.
Use this tool when you need to calculate, analyze data, or generate charts/plots.
It can create images with libraries such as matplotlib, seaborn, or PIL. To show a
chart or image to the user, save it under the `output/` directory relative to the
execution path, for example `plt.savefig("output/chart.png", dpi=300,
bbox_inches="tight")`. Files saved under `output/` will be returned and displayed
to the user when possible. Chinese fonts for matplotlib charts are configured
automatically; do not override them unless necessary. Do not rely on `plt.show()`
as the only output; always save figures/images to `output/`. Send the whole script every time. The script
must be pure Python code, not markdown, and must not be wrapped in backticks.
Print any textual outputs or results so they can be captured.
The tool result is a JSON object. When files are generated, `file_list` contains
their accessible URLs. If images are generated, `image_markdown_list` contains
ready-to-use Markdown image snippets. Copy each `image_markdown_list` item
exactly into your final answer; do not rewrite or shorten signed URLs. If the
tool result has `exitcode` 0 and the requested files are present in `file_list`,
do not call this tool again for the same task; provide the final answer
immediately."""  # noqa: T201


class LocalExecutor(BaseExecutor):
    def __init__(self, minio: dict = None, **kwargs):
        super().__init__(minio, **kwargs)

    @property
    def description(self) -> str:
        return LOCAL_DESCRIPTION

    @staticmethod
    def infer_lang(code):
        """infer the language for the code.
        TODO: make it robust.
        """
        if code.startswith("python ") or code.startswith("pip") or code.startswith("python3 "):
            return "sh"

        # check if code is a valid python code
        try:
            compile(code, "test", "exec")
            return "python"
        except SyntaxError:
            # not a valid python code
            return UNKNOWN

    @staticmethod
    def insert_set_font_code(code: str) -> str:
        """判断python代码中是否导入了matplotlib库，如果有则插入设置字体的代码"""

        split_code = code.split('\n')
        cache_file = matplotlib.get_cachedir()
        font_cache = glob.glob(f'{cache_file}/fontlist*')

        for cache in font_cache:
            os.remove(cache)

        # todo: 如果生成的代码中已经有了设置字体的代码，可能会导致该段代码失效
        if 'matplotlib' in code:
            pattern = re.compile(r'(import matplotlib|from matplotlib)')
            index = max(i for i, line in enumerate(split_code) if pattern.search(line))
            font_path, font_family = LocalExecutor.get_matplotlib_cjk_font()
            add_font_code = f'matplotlib.font_manager.fontManager.addfont({font_path!r})\n' if font_path else ''
            split_code.insert(
                index + 1,
                f'import matplotlib\nimport matplotlib.font_manager\n'
                f'{add_font_code}'
                f'matplotlib.rc("font", family={font_family!r})\n'
                f'matplotlib.rcParams["axes.unicode_minus"] = False',
            )

        return '\n'.join(split_code)

    @staticmethod
    def get_matplotlib_cjk_font() -> tuple[str | None, str]:
        preferred_fonts = [
            'Microsoft YaHei',
            'Noto Sans SC',
            'SimHei',
            'SimSun',
            'DengXian',
            'WenQuanYi Zen Hei',
            'Arial Unicode MS',
        ]
        available_fonts = {font.name: font.fname for font in font_manager.fontManager.ttflist}
        for font_name in preferred_fonts:
            font_path = available_fonts.get(font_name)
            if font_path:
                return font_path, font_name

        windows_font_candidates = [
            ('Microsoft YaHei', r'C:\Windows\Fonts\msyh.ttc'),
            ('Noto Sans SC', r'C:\Windows\Fonts\NotoSansSC-VF.ttf'),
            ('SimHei', r'C:\Windows\Fonts\simhei.ttf'),
            ('SimSun', r'C:\Windows\Fonts\simsun.ttc'),
        ]
        linux_font_candidates = [
            ('Noto Sans CJK SC', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'),
            ('Noto Sans SC', '/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf'),
            ('Noto Sans SC', '/usr/share/fonts/opentype/noto/NotoSansSC-Regular.otf'),
            ('Source Han Sans SC', '/usr/share/fonts/opentype/source-han-sans/SourceHanSansSC-Regular.otf'),
            ('Source Han Sans CN', '/usr/share/fonts/adobe-source-han-sans/SourceHanSansCN-Regular.otf'),
            ('WenQuanYi Zen Hei', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc'),
            ('WenQuanYi Micro Hei', '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc'),
            ('AR PL UMing CN', '/usr/share/fonts/truetype/arphic/uming.ttc'),
        ]
        for font_name, font_path in windows_font_candidates + linux_font_candidates:
            if os.path.exists(font_path):
                return font_path, font_name
        return None, 'sans-serif'

    @staticmethod
    def extract_code(
            text: str, pattern: str = CODE_BLOCK_PATTERN, detect_single_line_code: bool = False
    ) -> List[Tuple[str, str]]:
        """Extract code from a text.

        Args:
            text (str): The text to extract code from.
            pattern (str, optional): The regular expression pattern for finding the
                code block. Defaults to CODE_BLOCK_PATTERN.
            detect_single_line_code (bool, optional): Enable the new feature for
                extracting single line code. Defaults to False.

        Returns:
            list: A list of tuples, each containing the language and the code.
              If there is no code block in the input text, the language would be "unknown".
              If there is code block but the language is not specified, the language would be "".
        """
        if not detect_single_line_code:
            match = re.findall(pattern, text, flags=re.DOTALL)
            return match if match else [(UNKNOWN, text)]

        # Extract both multi-line and single-line code block, separated by the | operator
        # `{3}(\w+)?\s*([\s\S]*?)`{3}: Matches multi-line code blocks.
        #    The (\w+)? matches the language, where the ? indicates it is optional.
        # `([^`]+)`: Matches inline code.
        code_pattern = re.compile(r"`{3}(\w+)?\s*([\s\S]*?)`{3}|`([^`]+)`")
        code_blocks = code_pattern.findall(text)

        # Extract the individual code blocks and languages from the matched groups
        extracted = []
        for lang, group1, group2 in code_blocks:
            if group1:
                extracted.append((lang.strip(), group1.strip()))
            elif group2:
                extracted.append(("", group2.strip()))

        return extracted

    @staticmethod
    def _cmd(lang):
        if lang.startswith('python') or lang in ['bash', 'sh', 'powershell']:
            return lang
        if lang in ['shell']:
            return 'sh'
        if lang in ['ps1']:
            return 'powershell'
        raise NotImplementedError(f'{lang} not recognized in code execution')

    @classmethod
    def _execute_code(cls,
                      code: Optional[str] = None,
                      timeout: Optional[int] = None,
                      filename: Optional[str] = None,
                      work_dir: Optional[str] = None,
                      lang: Optional[str] = 'python',
                      file_path: Optional[str] = None):
        cmd = [
            sys.executable if lang.startswith('python') else cls._cmd(lang),
            f'.\\{filename}' if WIN32 else filename,
        ]
        if WIN32:
            logger.warning('SIGALRM is not supported on Windows. No timeout will be enforced.')
            result = subprocess.run(
                cmd,
                cwd=work_dir,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
            )
        else:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(
                    subprocess.run,
                    cmd,
                    cwd=work_dir,
                    capture_output=True,
                    text=True,
                    encoding='utf-8',
                    errors='replace',
                )
                try:
                    result = future.result(timeout=timeout)
                except TimeoutError:
                    return 1, TIMEOUT_MSG, ""
        if result.returncode:
            logs = result.stderr
            if file_path is not None:
                abs_path = str(Path(file_path).absolute())
                logs = logs.replace(str(abs_path), '').replace(filename, '')
            else:
                abs_path = str(Path(work_dir).absolute()) + PATH_SEPARATOR
                logs = logs.replace(str(abs_path), '')
        else:
            logs = result.stdout
        return result.returncode, logs, ""

    @classmethod
    def execute_code(
            cls,
            code: Optional[str] = None,
            timeout: Optional[int] = None,
            filename: Optional[str] = None,
            work_dir: Optional[str] = None,
            lang: Optional[str] = 'python',
    ) -> Tuple[int, str, str]:
        if all((code is None, filename is None)):
            error_msg = f'Either {code=} or {filename=} must be provided.'
            logger.error(error_msg)
            raise AssertionError(error_msg)

        timeout = timeout or DEFAULT_TIMEOUT
        original_filename = filename

        if filename is None:
            code_hash = md5(code.encode()).hexdigest()
            # create a file with a automatically generated name
            filename = f"tmp_code_{code_hash}.{'py' if lang.startswith('python') else lang}"
        if work_dir is None:
            work_dir = WORKING_DIR
        filepath = os.path.join(work_dir, filename)
        file_dir = os.path.dirname(filepath)
        os.makedirs(file_dir, exist_ok=True)
        (Path(file_dir) / 'output').mkdir(exist_ok=True, parents=True)
        if code is not None:
            if lang.startswith('python'):
                code = cls.with_utf8_text_io(code)
            with open(filepath, 'w', encoding='utf-8') as fout:
                fout.write(code)
        try:
            return cls._execute_code(code=code, timeout=timeout, filename=filename, work_dir=work_dir, lang=lang,
                                     file_path=filepath)
        finally:
            if filepath is not None:
                os.remove(filepath)

    def run_with_dir(self, code: str, dir_path: str, lang: str) -> (int, str, list):
        """在指定目录下运行代码，并返回日志和生成的文件列表"""
        exitcode, logs, _ = self.execute_code(
            code,
            work_dir=dir_path,
            lang=lang,
        )
        logs = logs or ''
        logs += '\n' + logs
        file_list = []
        if exitcode != 0:
            return exitcode, logs, file_list

        # 获取文件
        for root, dirs, files in os.walk(dir_path):
            for name in files:
                file_name = os.path.join(root, name)
                file_ext = os.path.splitext(name)[-1]
                try:
                    file_list.append(self.upload_minio(f"{uuid.uuid4().hex}{file_ext}", file_name))
                except Exception as exc:
                    error = self._format_upload_error(exc, file_name)
                    logger.exception("code interpreter output upload failed: {}", error)
                    return UPLOAD_ERROR_EXIT_CODE, logs + "\n" + error, file_list
        # 同步执行结果文件到本地同步目录
        if self.local_sync_path and os.path.exists(self.local_sync_path):
            files_info = list(os.scandir(dir_path))
            self.sync_files_to_local(files_info, dir_path)
        return exitcode, logs, file_list

    def _format_upload_error(self, exc: Exception, file_name: str) -> str:
        error_text = str(exc)
        error_text = re.sub(r'<[^>]+>', ' ', error_text)
        error_text = re.sub(r'\s+', ' ', error_text).strip()
        if len(error_text) > 500:
            error_text = error_text[:500] + '...'
        return json.dumps({
            "error_type": "code_interpreter_upload_failed",
            "message": "Python code executed successfully, but generated files could not be uploaded or signed.",
            "file": os.path.basename(file_name),
            "minio_endpoint": self.minio.get('endpoint') if self.minio else None,
            "minio_sharepoint": self.minio.get('sharepoint') if self.minio else None,
            "minio_share_schema": self.minio.get('share_schema') if self.minio else None,
            "detail": error_text,
            "retryable": False,
        }, ensure_ascii=False)

    def run(self, code: str) -> Any:
        code_blocks = self.extract_code(code)
        logs_all = ''
        all_file_list = []
        for i, code_block in enumerate(code_blocks):
            lang, code = code_block
            lang = self.infer_lang(code)
            code = self.insert_set_font_code(code)
            if self.local_sync_path and os.path.exists(self.local_sync_path):
                exit_code, logs, file_list = self.run_with_dir(code, dir_path=self.local_sync_path, lang=lang)
            else:
                with tempfile.TemporaryDirectory() as temp_dir:
                    exit_code, logs, file_list = self.run_with_dir(code, dir_path=temp_dir, lang=lang)
            if exit_code != 0:
                return {
                    'exitcode': exit_code,
                    'log': logs,
                    'file_list': all_file_list,
                    'image_markdown_list': self.build_image_markdown_list(all_file_list),
                }
            logs_all += "\n" + logs
            all_file_list += file_list

        return {
            'exitcode': 0,
            'log': logs_all,
            'file_list': all_file_list,
            'image_markdown_list': self.build_image_markdown_list(all_file_list),
        }

    def sync_files_to_local(self, files_info: List[DirEntry], root_path: str):
        if not files_info:
            return
        for file in files_info:
            # ignore hidden files
            if file.name.startswith("."):
                continue
            if file.is_file():
                self.download_file(file, root_path)
            else:
                new_files_info = os.scandir(file.path)
                self.sync_files_to_local(list(new_files_info), root_path)

    def download_file(self, file_info: DirEntry, root_path: str):
        relative_path = file_info.path.replace(root_path, "").lstrip(os.sep)
        local_path = os.path.join(self.local_sync_path, relative_path)
        local_dir = os.path.dirname(local_path)
        os.makedirs(local_dir, exist_ok=True)
        shutil.move(file_info.path, local_path)


if __name__ == '__main__':
    tmp_executor = LocalExecutor(minio={}, )
    result = tmp_executor.run(
        code="""import os\nwith open("output/test2.txt", "w") as f:\n    f.write("Hello, E2222B!")\nprint("File written to output/test.txt")""")
    result2 = tmp_executor.run(
        code="""import os\nwith open("output/test2.txt", "r") as f:\n    content = f.read()\n    print(f"File read from output/test2.txt=={content}")""")
    print(result)
    print(result2)
