import json

from langchain_core.messages import ToolMessage

from bisheng.chat.tool_link_restore import restore_tool_file_links


def make_code_interpreter_message(file_list):
    return ToolMessage(
        content=json.dumps({
            'exitcode': 0,
            'file_list': file_list,
            'image_markdown_list': [],
        }),
        name='bisheng_code_interpreter',
        tool_call_id='tool-call-1',
    )


def test_restore_tool_file_links_replaces_rewritten_markdown_link():
    original_link = (
        '/tmp-dir/a.md?X-Amz-Algorithm=AWS4-HMAC-SHA256'
        '&X-Amz-Signature=correct'
    )
    wrong_link = (
        'https://minio.us-east-1.amazonaws.com/a.md?X-Amz-Algorithm=AWS4-HMAC-SHA256'
        '&X-Amz-Signature=correct'
    )
    answer = f'请下载：[下载攻略]({wrong_link})'

    restored = restore_tool_file_links(
        answer,
        [make_code_interpreter_message([original_link])],
    )

    assert restored == f'请下载：[下载攻略]({original_link})'
    assert wrong_link not in restored


def test_restore_tool_file_links_keeps_original_link_unchanged():
    original_link = '/tmp-dir/a.md?X-Amz-Signature=correct'
    answer = f'请下载：[下载攻略]({original_link})'

    assert restore_tool_file_links(
        answer,
        [make_code_interpreter_message([original_link])],
    ) == answer


def test_restore_tool_file_links_appends_missing_original_link():
    original_link = '/tmp-dir/a.md?X-Amz-Signature=correct'
    answer = 'Markdown 文件已生成。'

    restored = restore_tool_file_links(
        answer,
        [make_code_interpreter_message([original_link])],
    )

    assert restored == f'{answer}\n\n[下载文件]({original_link})'


def test_restore_tool_file_links_preserves_multiple_unique_links_in_order():
    first_link = '/tmp-dir/a.md?X-Amz-Signature=first'
    second_link = '/tmp-dir/b.csv?X-Amz-Signature=second'
    answer = '文件已生成。'

    restored = restore_tool_file_links(
        answer,
        [make_code_interpreter_message([first_link, second_link, first_link])],
    )

    assert restored == (
        f'{answer}\n\n'
        f'[下载文件 1]({first_link})\n\n'
        f'[下载文件 2]({second_link})'
    )


def test_restore_tool_file_links_replaces_rewritten_bare_url():
    original_link = '/tmp-dir/a.md?X-Amz-Signature=correct'
    wrong_link = 'https://minio.us-east-1.amazonaws.com/a.md?X-Amz-Signature=correct'
    answer = f'下载地址：{wrong_link}'

    restored = restore_tool_file_links(
        answer,
        [make_code_interpreter_message([original_link])],
    )

    assert restored == f'下载地址：{original_link}'
