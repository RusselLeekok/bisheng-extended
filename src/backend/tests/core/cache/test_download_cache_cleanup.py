import os
import time

from bisheng.core.cache.utils import cleanup_download_cache


def _write_file(path, size, mtime):
    path.write_bytes(b'x' * size)
    os.utime(path, (mtime, mtime))


def test_cleanup_download_cache_removes_oldest_files(tmp_path):
    now = time.time()
    old_file = tmp_path / 'old.jpg'
    middle_file = tmp_path / 'middle.jpg'
    new_file = tmp_path / 'new.jpg'
    _write_file(old_file, 60, now - 30)
    _write_file(middle_file, 60, now - 20)
    _write_file(new_file, 60, now - 10)

    deleted = cleanup_download_cache(tmp_path, max_bytes=120, target_bytes=80)

    assert deleted == 2
    assert not old_file.exists()
    assert not middle_file.exists()
    assert new_file.exists()


def test_cleanup_download_cache_preserves_current_file(tmp_path):
    now = time.time()
    old_file = tmp_path / 'old.jpg'
    current_file = tmp_path / 'current.jpg'
    _write_file(old_file, 80, now - 30)
    _write_file(current_file, 80, now - 40)

    deleted = cleanup_download_cache(tmp_path, max_bytes=100, target_bytes=50,
                                     preserve_paths={current_file})

    assert deleted == 1
    assert not old_file.exists()
    assert current_file.exists()
