"""Services: analytics aggregation and file-manager reveal."""

from app.services import file_service
from app.services.analytics_service import AnalyticsReport, analyze_directory
from app.core.scanner import FileInfo


def _info(path, size, category, ext):
    return FileInfo(path=path, size=size, modified=0.0,
                    extension=ext, category=category)


def test_analytics_from_files(tmp_path):
    files = [
        _info(tmp_path / "a.pdf", 300, "Documents", "pdf"),
        _info(tmp_path / "b.pdf", 100, "Documents", "pdf"),
        _info(tmp_path / "c.mp3", 50, "Audio", "mp3"),
        _info(tmp_path / "d", 25, "Others", ""),
    ]
    report = AnalyticsReport.from_files(tmp_path, files)
    assert report.total_files == 4
    assert report.total_bytes == 475
    assert report.category_files["Documents"] == 2
    assert report.category_bytes["Documents"] == 400
    assert report.extension_files["pdf"] == 2
    assert report.largest_files[0].path.name == "a.pdf"
    assert len(report.largest_files) == 4


def test_analyze_directory(tmp_path):
    (tmp_path / "doc.pdf").write_bytes(b"12345678")
    (tmp_path / "img.png").write_bytes(b"1234")
    nested = tmp_path / "sub"
    nested.mkdir()
    (nested / "song.mp3").write_bytes(b"12")
    report = analyze_directory(tmp_path, recursive=False)
    assert report.total_files == 2
    assert report.category_files == {"Documents": 1, "Images": 1}
    recursive = analyze_directory(tmp_path, recursive=True)
    assert recursive.total_files == 3
    assert recursive.category_files["Audio"] == 1


def test_reveal_in_file_manager_invokes_opener(tmp_path, monkeypatch):
    calls = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            calls.append(args)

    monkeypatch.setattr(file_service.subprocess, "Popen", FakePopen)
    target = tmp_path / "somefile.txt"
    target.write_bytes(b"x")
    assert file_service.reveal_in_file_manager(target) is True
    assert calls and calls[0][-1] == str(tmp_path)


def test_reveal_missing_opener_returns_false(tmp_path, monkeypatch):
    def raising_popen(*args, **kwargs):
        raise OSError("no opener")

    monkeypatch.setattr(file_service.subprocess, "Popen", raising_popen)
    assert file_service.reveal_in_file_manager(tmp_path) is False
