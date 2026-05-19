import os

from langchain_core.documents import Document

from bisheng.api.services.md_from_docx import handler as docx_handler
from bisheng.api.services.md_from_excel import handler as excel_handler
from bisheng.api.services.md_from_html import handler as html_handler
from bisheng.api.services.md_from_pdf import handler as pdf_handler
from bisheng.api.services.md_from_pptx import handler as pptx_handler
from bisheng.api.services.md_post_processing import post_processing
from bisheng.core.cache.utils import CACHE_DIR
from bisheng.core.storage.minio.minio_manager import get_minio_storage_sync


def combine_multiple_md_files_to_raw_texts(
        path,
) -> tuple[list[Document], list[Document]]:
    """
    combine multiple md file to raw texts including meta-data list.
    Args:
        path: the directory containing the md files.
    Returns:
        0: split raw texts, each text is a Document object.
        1: a single Document object containing all the texts combined.
    """

    files = sorted([f for f in os.listdir(path)])
    raw_texts = []

    # A file corresponds to only one complete Document Objects, texts It is only after cuttingchunkContents
    documents = [Document(page_content="", metadata={})]

    for file_name in files:
        full_file_name = f"{path}/{file_name}"
        with open(full_file_name, "r", encoding="utf-8") as f:
            content = f.read()
            raw_texts.append(Document(page_content=content, metadata={}))
            documents[0].page_content += content
    return raw_texts, documents


def convert_file_to_md(
        file_name,
        input_file_name,
        header_rows=[0, 1],
        data_rows=10,
        append_header=True,
        knowledge_id=None,
        retain_images=True,
):
    """
    The main function that handles file conversions.
    Args:
        file_name:
        input_file_name:
        header_rows:
        data_rows:
        append_header:
        knowledge_id:
    """
    file_name = file_name.lower()
    md_file_name = None
    local_image_dir = None
    include_cache_dir = True
    doc_id = None
    if file_name.endswith(".docx") or file_name.endswith(".doc"):
        md_file_name, local_image_dir, doc_id = docx_handler(CACHE_DIR, input_file_name)
    elif file_name.endswith(".pptx") or file_name.endswith(".ppt"):
        md_file_name, local_image_dir, doc_id = pptx_handler(CACHE_DIR, input_file_name)
        include_cache_dir = False
    elif (
            file_name.endswith(".xlsx")
            or file_name.endswith(".xls")
            or file_name.endswith(".csv")
    ):
        md_file_name, local_image_dir, doc_id = excel_handler(
            CACHE_DIR, input_file_name, header_rows, data_rows, append_header
        )
        local_image_dir = None
        return md_file_name, local_image_dir, doc_id
    elif (
            file_name.endswith(".html")
            or file_name.endswith(".htm")
            or file_name.endswith(".mhtml")
    ):
        (
            md_file_name,
            local_image_dir,
            doc_id,
        ) = html_handler(CACHE_DIR, input_file_name)
        include_cache_dir = False
    elif file_name.endswith("pdf"):
        md_file_name, local_image_dir, doc_id = pdf_handler(CACHE_DIR, input_file_name)
        include_cache_dir = True
    else:
        raise ValueError(f"unsupported file type {file_name} for conversion to markdown.")

    return replace_image_url(
        md_file_name,
        local_image_dir,
        doc_id,
        include_cache_dir,
        knowledge_id=knowledge_id,
        retain_images=retain_images,
    )


def replace_image_url(
        md_file_name,
        local_image_dir,
        doc_id,
        include_cache_dir,
        knowledge_id=None,
        retain_images=True,
):
    """
    Usage:
        user the same bucket as origin file located.
    Args:
        md_file_name:
        local_image_dir:
        doc_id:
        knowledge_id:
            if the knowledge_id is None, this process will be interrupted,
            because the image files wouldn't be put into minio
    """
    from bisheng.api.services.knowledge_imp import KnowledgeUtils

    minio_bucket = get_minio_storage_sync().bucket
    url_for_replacement = local_image_dir
    if not include_cache_dir:
        url_for_replacement = doc_id

    if md_file_name and local_image_dir and doc_id:
        with open(md_file_name, "r", encoding="utf-8") as f:
            content = f.read()
        for file_name in os.listdir(local_image_dir):
            local_file_name = os.path.join(local_image_dir, file_name)
            if not os.path.isfile(local_file_name):
                continue
            object_name = KnowledgeUtils.get_hashed_image_object_name(local_file_name, knowledge_id)
            minio_image_url = f"/{minio_bucket}/{object_name}"
            content = content.replace(f"{url_for_replacement}/{file_name}", minio_image_url)
            content = content.replace(f"{url_for_replacement}\\{file_name}", minio_image_url)

        with open(md_file_name, "w", encoding="utf-8") as f:
            f.write(content)
    post_processing(md_file_name, retain_images)
    return md_file_name, local_image_dir, doc_id
