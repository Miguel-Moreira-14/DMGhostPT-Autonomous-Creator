import unittest
from unittest.mock import Mock,patch
from pathlib import Path
from tempfile import TemporaryDirectory
import creator

class Playback(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"Clip 01.mp4"
        self.path.touch()
        self.app=Mock(page="Biblioteca")
        self.app.selected.return_value="a"
        self.launch=patch("os.startfile",create=True).start()
        self.addCleanup(patch.stopall)

    def play(self,**item):
        self.app.snapshot={"a":(None,None,None,item)}
        creator.App.play_selected(self.app)

    def test_video(self):
        self.play(path=str(self.path))
        self.launch.assert_called_once_with(str(self.path))
        self.app.editor.assert_not_called()

    def test_backtrack(self):
        self.app.lib.rows.return_value=[(str(self.path),)]
        self.play(asset="live",token="t")
        self.launch.assert_called_once_with(str(self.path))

    def test_project(self):
        self.play(path="cut.dmgclip")
        self.launch.assert_not_called()
        self.app.editor.assert_called_once()

    def test_invalid(self):
        with self.assertRaises(ValueError):
            creator.play_video(self.path.with_suffix(".exe"))
        with self.assertRaises(ValueError):
            creator.play_interval(self.path,2,1,self.path.parent)
        self.launch.assert_not_called()
