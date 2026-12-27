"""Global app import is isolated from the user's real storage, including collection."""
import os
import tempfile

_temporary=tempfile.TemporaryDirectory(prefix='dmghost-test-global-')
_previous=os.environ.get('DMGHOST_DATA_DIR')
os.environ['DMGHOST_DATA_DIR']=_temporary.name


def pytest_unconfigure(config):
    if _previous is None: os.environ.pop('DMGHOST_DATA_DIR',None)
    else: os.environ['DMGHOST_DATA_DIR']=_previous
    _temporary.cleanup()
