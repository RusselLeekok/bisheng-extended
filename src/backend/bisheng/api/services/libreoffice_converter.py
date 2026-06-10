import os
import shutil  # For checking if the executable is in PATH
import subprocess
import tempfile

from loguru import logger


def get_libreoffice_path():
    """
    Tries to find the LibreOffice executable.
    prerequisites:

    1. install libreoffice
    2. linux:
        sudo apt-get install libreoffice
        sudo yum install libreoffice-headless
    3. macos:
        brew install libreoffice
    """
    if shutil.which("soffice"):
        return "soffice"
    if shutil.which("libreoffice"):
        return "libreoffice"
    # Common Windows paths
    windows_paths = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]
    for path in windows_paths:
        if os.path.exists(path):
            return path
    return None


def _convert_file_extension(input_path, convert_extension, output_dir=None, except_file_ext=None):
    if not os.path.isabs(input_path):
        input_path = os.path.abspath(input_path)
    if not os.path.exists(input_path):
        logger.debug(f"Error: Input file not found at '{input_path}'")
        return None
    if output_dir is None:
        output_dir = os.path.dirname(input_path)
    else:
        if not os.path.isabs(output_dir):
            output_dir = os.path.abspath(output_dir)
        if not os.path.exists(output_dir):
            try:
                os.makedirs(output_dir, exist_ok=True)
                logger.debug(f"Created output directory: '{output_dir}'")
            except OSError as e:
                logger.debug(f"Error creating output directory '{output_dir}': {e}")
                return None
    # Check if libreoffice_exec is in PATH if it's not a full path
    soffice_path = get_libreoffice_path()
    if not soffice_path:
        logger.debug(
            "Error: LibreOffice (soffice) command not found. Please install LibreOffice and ensure it's in your PATH, or adjust 'get_libreoffice_path()'."
        )
        return False

    base_name = os.path.basename(input_path)
    file_name_no_ext = os.path.splitext(base_name)[0]
    output_path = os.path.join(output_dir, f"{file_name_no_ext}.{except_file_ext}")

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            command = [
                soffice_path,
                "--headless",  # Run in headless mode (no GUI)
                "-env:SingleAppInstance=false",
                f"-env:UserInstallation=file://{tmp_dir}",
                "--convert-to",
                convert_extension,
                "--outdir",
                output_dir,  # Specify the output directory
                input_path,  # The input file
            ]
            logger.debug(f"Executing command: {' '.join(command)}")
            process = subprocess.run(
                command, check=True, capture_output=True, text=True, timeout=180
            )  # 120 seconds timeout
        logger.debug(f"LibreOffice STDOUT: {process.stdout}")
        if process.stderr:  # LibreOffice sometimes logger.debugs info to stderr even on success
            logger.debug(f"LibreOffice STDERR: {process.stderr}")

        # Check if the file was actually created
        # LibreOffice creates the file with the correct name in the output_dir
        if os.path.exists(output_path):
            # If output_docx_path is different (it shouldn't be with this logic, but for safety)
            logger.debug(f"Successfully converted '{input_path}' to '{output_path}'")
            return output_path
        else:
            # This case should ideally not happen if subprocess.run didn't raise an error
            # and LibreOffice worked as expected.
            logger.debug(
                f"Error: Conversion command seemed to succeed, but output file '{output_path}' not found."
            )
            return None

    except FileNotFoundError:
        logger.debug(
            f"Error: The LibreOffice executable '{soffice_path}' was not found."
        )
        logger.debug(
            "Ensure LibreOffice is installed and the command is in your PATH or provide the full path."
        )
        return None
    except subprocess.CalledProcessError as e:
        logger.debug(f"Error during LibreOffice conversion for '{input_path}':")
        logger.debug(f"Command: {' '.join(e.cmd)}")
        logger.debug(f"Return code: {e.returncode}")
        logger.debug(f"STDOUT: {e.stdout}")
        logger.debug(f"STDERR: {e.stderr}")
        return None
    except subprocess.TimeoutExpired:
        logger.debug(f"Error: LibreOffice conversion for '{input_path}' timed out.")
        return None
    except Exception as e:
        logger.debug(
            f"An unexpected error occurred during conversion of '{input_path}': {e}"
        )
        return None


def convert_doc_to_docx(input_doc_path, output_dir=None):
    """
    Converts a .doc file to .docx using LibreOffice/soffice command line.

    Args:
        input_doc_path (str): The absolute path to the input .doc file.
        output_dir (str, optional): The directory to save the converted .docx file.
                                    If None, saves in the same directory as the input file.
        libreoffice_exec (str, optional): The command name or full path of the
                                          LibreOffice executable (e.g., 'libreoffice',
                                          'soffice', or '/opt/libreoffice7.x/program/soffice').

    Returns:
        str: The path to the converted .docx file if successful, None otherwise.
    """
    if not input_doc_path.lower().endswith((".doc", ".docx")):
        logger.debug(f"Error: Input file '{input_doc_path}' is not a .doc file.")
        return None
    converted_path = _convert_file_extension(input_doc_path, "docx:Office Open XML Text", output_dir, except_file_ext="docx")
    if converted_path:
        return converted_path
    return _convert_doc_to_docx_with_word(input_doc_path, output_dir)


def _convert_doc_to_docx_with_word(input_path, output_dir=None):
    if os.name != "nt":
        return None
    if not os.path.isabs(input_path):
        input_path = os.path.abspath(input_path)
    if output_dir is None:
        output_dir = os.path.dirname(input_path)
    elif not os.path.isabs(output_dir):
        output_dir = os.path.abspath(output_dir)
    try:
        os.makedirs(output_dir, exist_ok=True)
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        word = None
        doc = None
        output_path = os.path.join(
            output_dir,
            f"{os.path.splitext(os.path.basename(input_path))[0]}.docx",
        )
        if os.path.exists(output_path):
            os.remove(output_path)
        try:
            word = win32com.client.DispatchEx("Word.Application")
            word.Visible = False
            doc = word.Documents.Open(
                input_path,
                ConfirmConversions=False,
                ReadOnly=True,
                AddToRecentFiles=False,
            )
            # 12 代表 wdFormatXMLDocument (docx)
            doc.SaveAs2(output_path, FileFormat=12)
        finally:
            if doc is not None:
                doc.Close()
            if word is not None:
                word.Quit()
            pythoncom.CoUninitialize()
        if os.path.exists(output_path):
            logger.debug(f"Successfully converted '{input_path}' to '{output_path}' with Word.")
            return output_path
        logger.debug(f"Word conversion finished but output file '{output_path}' was not found.")
        return None
    except Exception as e:
        logger.debug(f"Word conversion failed for '{input_path}': {e}")
        return None


def convert_ppt_to_pdf(input_path, output_dir=None):
    """
    Converts .ppt or .pptx to PDF using LibreOffice soffice command.

    Args:
        input_path (str): Path to the .ppt or .pptx file.
        output_dir (str, optional): Directory to save the PDF.
                                    Defaults to the same directory as the input file.
    """
    if not input_path.lower().endswith((".ppt", ".pptx")):
        logger.debug(f"Error: {input_path} is not a .ppt or .pptx file.")
        return False

    return _convert_file_extension(input_path, "pdf", output_dir, except_file_ext="pdf")


def convert_ppt_to_pptx(input_path, output_dir=None):
    """
    Converts .ppt to .pptx using LibreOffice soffice command.

    Args:
        input_path (str): Path to the .ppt file.
        output_dir (str, optional): Directory to save the .pptx.
                                    Defaults to the same directory as the input file.
    """
    if not input_path.lower().endswith(".ppt"):
        logger.debug(f"Error: {input_path} is not a .ppt file.")
        return False
    converted_path = _convert_file_extension(input_path, "pptx", output_dir, except_file_ext="pptx")
    if converted_path:
        return converted_path
    return _convert_ppt_to_pptx_with_powerpoint(input_path, output_dir)


def _convert_ppt_to_pptx_with_powerpoint(input_path, output_dir=None):
    if os.name != "nt":
        return None
    if not os.path.isabs(input_path):
        input_path = os.path.abspath(input_path)
    if output_dir is None:
        output_dir = os.path.dirname(input_path)
    elif not os.path.isabs(output_dir):
        output_dir = os.path.abspath(output_dir)
    try:
        os.makedirs(output_dir, exist_ok=True)
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        powerpoint = None
        presentation = None
        output_path = os.path.join(
            output_dir,
            f"{os.path.splitext(os.path.basename(input_path))[0]}.pptx",
        )
        if os.path.exists(output_path):
            os.remove(output_path)
        try:
            powerpoint = win32com.client.DispatchEx("PowerPoint.Application")
            presentation = powerpoint.Presentations.Open(
                input_path,
                WithWindow=False,
                ReadOnly=True,
                Untitled=False,
            )
            presentation.SaveAs(output_path, 24)
        finally:
            if presentation is not None:
                presentation.Close()
            if powerpoint is not None:
                powerpoint.Quit()
            pythoncom.CoUninitialize()
        if os.path.exists(output_path):
            logger.debug(f"Successfully converted '{input_path}' to '{output_path}' with PowerPoint.")
            return output_path
        logger.debug(f"PowerPoint conversion finished but output file '{output_path}' was not found.")
        return None
    except Exception as e:
        logger.debug(f"PowerPoint conversion failed for '{input_path}': {e}")
        return None


if __name__ == "__main__":
    file_name = "/Users/tju/Resources/docs/docx/resume.doc"
    convert_doc_to_docx(file_name, output_dir="/Users/tju/Resources/docs/docx")
    logger.debug(f"{os.path.basename(file_name)}/x")
