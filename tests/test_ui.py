import os
import pytest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication
from studio.ui import Window

def test_editor_smoke():
    app=QApplication.instance() or QApplication([])
    window=Window()
    before=len(window.p.layers)
    window.add_layer();assert len(window.p.layers)==before+1
    window.brush.setCurrentIndex(window.brush.findData('Paint'));window.paint_cell(1,1)
    assert window.p.layers[-1].grid.chars[1,1]==ord('@')
    window.undo();assert window.p.layers[-1].grid.alpha[1,1]==0
    window.redo();assert window.p.layers[-1].grid.alpha[1,1]==255
    window.dirty=False;window.close()


def test_import_reconvert_preserves_layers(tmp_path, monkeypatch):
    from PIL import Image
    import numpy as np
    from PySide6.QtWidgets import QFileDialog
    from studio.model import Effect
    app=QApplication.instance() or QApplication([])
    window=Window()
    path=tmp_path/'photo.png'
    Image.new('RGB',(200,100),(210,60,20)).save(path)
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *args:(str(path),''))
    window.import_image()
    assert window.p.rows==40 and window.mode.currentData()=='detail'
    assert window.reconvert.isEnabled()
    window.p.layers[0].effect=Effect('sway',1.5)
    window.add_layer()
    assert not window.reconvert.isEnabled()
    top=window.p.layers[1]
    window.select_layer(1)
    assert window.reconvert.isEnabled()
    before=window.p.layers[0].grid.fg.copy()
    window.brightness.setValue(-.2)
    window.reconvert_image()
    assert window.p.layers[1] is top
    assert window.p.layers[0].effect.kind=='sway'
    assert not np.array_equal(before,window.p.layers[0].grid.fg)
    window.undo()
    assert np.array_equal(before,window.p.layers[0].grid.fg)
    window.dirty=False
    window.close()
