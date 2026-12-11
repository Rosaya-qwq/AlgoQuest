import pytest

from bot.services import ping


def test_ping_can_be_disabled(monkeypatch):
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_ENABLED", "false")
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_PATH", "missing.png")
    assert ping.ping_image() is None


def test_ping_relative_path_uses_project_root_and_sticker_mode(monkeypatch, tmp_path):
    image = tmp_path / "source/ping.png"
    image.parent.mkdir()
    image.write_bytes(b"image")
    monkeypatch.setattr(ping, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_ENABLED", "true")
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_PATH", "source/ping.png")
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_SUMMARY", "测试摘要")
    segment = ping.ping_image()
    assert segment.data == {"file": image.as_uri(), "summary": "测试摘要", "sub_type": 1}


def test_ping_reports_missing_file_and_supports_remote_image(monkeypatch):
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_ENABLED", "true")
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_PATH", "missing-image-for-test.png")
    with pytest.raises(FileNotFoundError):
        ping.ping_image()
    monkeypatch.setenv("ALGOQUEST_PING_IMAGE_PATH", "https://cdn.example/pong.gif")
    assert ping.ping_image().data["file"] == "https://cdn.example/pong.gif"


def test_ping_directory_randomly_selects_images_and_supports_new_files(monkeypatch,tmp_path):
    folder=tmp_path/'source/ping'
    folder.mkdir(parents=True)
    first=folder/'ping-001.png';first.write_bytes(b'first')
    second=folder/'ping-002.jpg';second.write_bytes(b'second')
    (folder/'notes.txt').write_text('not an image')
    monkeypatch.setattr(ping,'PROJECT_ROOT',tmp_path)
    monkeypatch.setenv('ALGOQUEST_PING_IMAGE_ENABLED','true')
    monkeypatch.setenv('ALGOQUEST_PING_IMAGE_PATH','source/ping')
    monkeypatch.setenv('ALGOQUEST_PING_IMAGE_SUMMARY','pong')
    seen=[]
    def choose(candidates):
        seen.append(candidates)
        return candidates[-1] if len(seen)!=2 else candidates[0]
    monkeypatch.setattr(ping.random,'choice',choose)
    assert ping.ping_image().data=={'file':second.as_uri(),'sub_type':1,'summary':'pong'}
    assert ping.ping_image().data['file']==first.as_uri()
    third=folder/'ping-003.GIF';third.write_bytes(b'third')
    assert ping.ping_image().data['file']==third.as_uri()
    assert seen==[[first,second],[first,second],[first,second,third]]


def test_ping_empty_directory_reports_failure(monkeypatch,tmp_path):
    monkeypatch.setenv('ALGOQUEST_PING_IMAGE_ENABLED','true')
    monkeypatch.setenv('ALGOQUEST_PING_IMAGE_PATH',str(tmp_path))
    with pytest.raises(FileNotFoundError,match='no supported images'):
        ping.ping_image()
