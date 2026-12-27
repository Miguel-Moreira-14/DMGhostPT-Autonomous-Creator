import hashlib
import subprocess
from urllib.parse import quote

import imageio_ffmpeg
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / 'data')) as session:
        yield session


@pytest.fixture(scope='session')
def videos(tmp_path_factory):
    root = tmp_path_factory.mktemp('synthetic-video-fixtures')
    paths = []
    for extension in ['mp4', 'mkv', 'mov']:
        path = root / ('fixture.' + extension)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-f', 'lavfi',
                        '-i', 'color=c=red:s=320x240:r=10:d=1', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', str(path)], check=True)
        paths.append(path)
    return paths


@pytest.mark.parametrize('index', [0, 1, 2])
def test_real_upload_formats_and_original_unchanged(client, videos, index):
    path = videos[index]
    original = path.read_bytes()
    result = client.post('/api/jobs', content=original, headers={'X-Filename': quote('Sessão ç ' + path.name)})
    assert result.status_code == 201, result.text
    job = result.json()
    assert job['status'] == 'stored'
    assert job['size'] == len(original)
    assert (job['width'], job['height']) == (320, 240)
    assert job['duration'] == 1
    assert 'stored_name' not in job
    store = client.app.state.store
    saved = store.uploads / store.get(job['id'])['stored_name']
    assert hashlib.sha256(saved.read_bytes()).digest() == hashlib.sha256(original).digest()
    assert path.read_bytes() == original
    assert client.get('/api/jobs/' + job['id']).json() == job
    assert client.get('/api/jobs').json()[0] == job
    assert list(store.temporary.iterdir()) == []


@pytest.mark.parametrize('filename,content,code', [
    ('bad.exe', b'x', 415), ('empty.mp4', b'', 413),
    ('fake.mp4', b'not a video', 422), ('fake.mkv', b'not a video', 422),
    ('broken.mp4', b'\x00\x00\x00\x20ftypisom' + b'0' * 40, 422),
    ('../outside.mp4', b'x', 400), ('C:\\outside.mp4', b'x', 400),
    ('', b'x', 400),
])
def test_invalid_uploads(client, filename, content, code):
    response = client.post('/api/jobs', content=content, headers={'X-Filename': quote(filename)})
    assert response.status_code == code, response.text
    assert not list(client.app.state.store.uploads.iterdir())
    assert not list(client.app.state.store.temporary.iterdir())


def test_limits_declared_and_streamed(tmp_path):
    with TestClient(create_app(tmp_path, max_bytes=8)) as client:
        assert client.post('/api/jobs', content=b'123456789', headers={'X-Filename':'x.mp4'}).status_code == 413
        assert client.post('/api/jobs', content=iter([b'12345',b'67890']), headers={'X-Filename':'x.mp4'}).status_code == 413
        assert not list(client.app.state.store.temporary.iterdir())


def test_security_and_missing_jobs(client):
    assert client.get('/api/health').json()['analysis_available'] is True
    assert client.get('/api/jobs/missing').status_code == 404
    assert client.get('/api/jobs', headers={'Host':'evil.example'}).status_code == 400
    assert client.post('/api/jobs', headers={'Origin':'https://evil.example'}).status_code == 403
    assert client.get('/api/jobs', headers={'Sec-Fetch-Site':'cross-site'}).status_code == 403


def test_restart_persistence_and_recovery(tmp_path, videos):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        job = client.post('/api/jobs',content=videos[0].read_bytes(),headers={'X-Filename':'ok.mp4'}).json()
        app.state.store.create('interrupted', 'partial.mp4', '2026-01-01T00:00:00Z')
        (app.state.store.temporary / 'interrupted.part').write_bytes(b'partial')
    with TestClient(create_app(tmp_path)) as client:
        assert client.get('/api/jobs/' + job['id']).json()['status'] == 'stored'
        assert client.get('/api/jobs/interrupted').json()['status'] == 'failed'
        assert not list(app.state.store.temporary.iterdir())


def test_disk_full(client, monkeypatch):
    from collections import namedtuple
    usage = namedtuple('usage', 'total used free')
    monkeypatch.setattr('backend.app.main.shutil.disk_usage', lambda _:usage(100, 99, 1))
    response = client.post('/api/jobs', content=b'hello',headers={'X-Filename':'ok.mp4'})
    assert response.status_code == 507
    assert client.get('/api/jobs').json() == []


def test_audio_only_is_rejected(client, tmp_path):
    path = tmp_path / 'audio.mp4'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-f', 'lavfi',
                    '-i', 'sine=frequency=440:duration=1', '-c:a', 'aac', str(path)], check=True)
    assert client.post('/api/jobs', content=path.read_bytes(), headers={'X-Filename':'audio.mp4'}).status_code == 422


def test_validator_timeout_cleans_temporary(client, videos, monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired('ffmpeg', 60)
    monkeypatch.setattr('backend.app.video.subprocess.run', timeout)
    response = client.post('/api/jobs',content=videos[0].read_bytes(),headers={'X-Filename':'timeout.mp4'})
    assert response.status_code == 422
    assert client.get('/api/jobs').json()[0]['status'] == 'failed'
    assert not list(client.app.state.store.temporary.iterdir())


def test_concurrent_upload_is_rejected(client, videos, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    started, release = Event(), Event()
    def wait_for_validation(*args):
        started.set()
        assert release.wait(5)
        return {'duration':1, 'width':320, 'height':240}
    monkeypatch.setattr('backend.app.main.inspect_video', wait_for_validation)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(client.post, '/api/jobs', content=videos[0].read_bytes(), headers={'X-Filename':'first.mp4'})
        try:
            assert started.wait(5)
            response = client.post('/api/jobs', content=videos[0].read_bytes(), headers={'X-Filename':'second.mp4'})
            assert response.status_code == 409
            assert client.get('/api/jobs').json()[0]['status'] == 'validating'
        finally:
            release.set()
        assert pending.result().status_code == 201
