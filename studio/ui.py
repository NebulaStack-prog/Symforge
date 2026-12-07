from __future__ import annotations
from pathlib import Path
from dataclasses import replace
import time
from PIL import Image
from PySide6.QtCore import Qt, QTimer, QRect, QThread, Signal, Slot
from PySide6.QtGui import QAction, QColor, QImage, QPainter, QKeySequence
from PySide6.QtWidgets import QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QSpinBox, QDoubleSpinBox, QSlider, QLineEdit, QCheckBox, QListWidget, QFileDialog, QMessageBox, QColorDialog, QSplitter, QScrollArea, QProgressDialog, QInputDialog, QApplication, QFrame, QTabWidget
from .model import Project, Grid, Layer, Effect, MAX_LAYERS
from .converter import convert, import_video, import_gif, RAMP, image_dimensions, motion_dimensions
from .procedural import generate, PRESETS
from . import __version__
from .render import Renderer, EFFECTS
from .export import export_png, export_txt, export_svg, export_animation, export_python
STYLE = """
QWidget { background:#181818; color:#e7e7e7; font-size:12px; }
QMainWindow, QMenuBar, QStatusBar { background:#111111; }
QMenuBar::item:selected, QMenu::item:selected { background:#363636; }
QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background:#252525; border:1px solid #3c3c3c; border-radius:4px; padding:5px;
}
QPushButton:hover { background:#363636; }
QPushButton:pressed { background:#454545; }
QPushButton:disabled { color:#737373; }
QPushButton#primary { background:#eeeeee; color:#151515; font-weight:bold; }
QPushButton#primary:hover { background:#ffffff; }
QListWidget { background:#121212; border:1px solid #343434; border-radius:4px; padding:2px; }
QListWidget::item { padding:7px; }
QListWidget::item:selected { background:#414141; color:#ffffff; }
QLabel#heading { font-weight:bold; color:#b5b5b5; font-size:11px; }
QTabWidget::pane { border:1px solid #333333; }
QTabBar::tab { background:#202020; color:#aaaaaa; padding:7px 9px; border-bottom:2px solid #303030; }
QTabBar::tab:selected { background:#292929; color:#ffffff; border-bottom:2px solid #dddddd; }
QSlider::groove:horizontal { height:4px; background:#3a3a3a; border-radius:2px; }
QSlider::handle:horizontal { background:#eeeeee; width:12px; margin:-5px 0; border-radius:6px; }
QSplitter::handle { background:#303030; }
QScrollArea { border:0; }
QStatusBar { color:#aaaaaa; }
"""

class Canvas(QWidget):
    clicked = Signal(int, int)
    stroke_started = Signal()
    stroke_finished = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(280, 220)
        self.image = None
        self.grid = (1, 1)
        self._last_cell = None
        self._drawing = False

    def set_image(self, img, cols, rows):
        raw = img.tobytes()
        self.image = QImage(raw, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()
        self.grid = (cols, rows)
        self.update()

    def image_rect(self):
        if self.image is None:
            return QRect()
        area = self.contentsRect().adjusted(10, 10, -10, -10)
        if area.width()<=0 or area.height()<=0:
            return QRect()
        size = self.image.size()
        size.scale(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        r = QRect(0,0,size.width(),size.height())
        r.moveCenter(area.center())
        return r

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.contentsRect(), QColor('#080808'))
        if self.image is None:
            return
        r = self.image_rect()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, r.width()<self.image.width())
        painter.drawImage(r, self.image)

    def cell_at(self, pt):
        r = self.image_rect()
        if not r.contains(pt) or not r.width() or not r.height():
            return None
        return (min(self.grid[0]-1,(pt.x()-r.x())*self.grid[0]//r.width()),
                min(self.grid[1]-1,(pt.y()-r.y())*self.grid[1]//r.height()))

    def _emit_cell(self, pt):
        cell = self.cell_at(pt)
        if cell is not None and cell != self._last_cell:
            self._last_cell = cell
            self.clicked.emit(*cell)

    def mousePressEvent(self, event):
        if event.button()==Qt.MouseButton.LeftButton and self.cell_at(event.position().toPoint()) is not None:
            self._drawing = True
            self._last_cell = None
            self.stroke_started.emit()
            self._emit_cell(event.position().toPoint())

    def mouseMoveEvent(self, event):
        if self._drawing and event.buttons() & Qt.MouseButton.LeftButton:
            self._emit_cell(event.position().toPoint())

    def mouseReleaseEvent(self, event):
        if self._drawing and event.button()==Qt.MouseButton.LeftButton:
            self._drawing = False
            self.stroke_finished.emit()
            self._last_cell = None

class Job(QThread):
    progress = Signal(int, int)
    success = Signal(object)
    failure = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.success.emit(self.fn(self.progress.emit, self.isInterruptionRequested))
        except Exception as exc:
            self.failure.emit(str(exc))

class Window(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle('Symforge  ' + __version__)
        self.setMinimumSize(820, 520)
        self.resize(1180, 760)
        self.setStyleSheet(STYLE)
        self.p = Project(120, 80, layers=[Layer('Слой 1', Grid.blank(120, 80))])
        self.source_image = None
        self.source_grid = None
        self.renderer = Renderer()
        self.selected = 0
        self.t = 0.0
        self.playing = False
        self.clock = 0.0
        self.anchor = 0.0
        self.path = None
        self.dirty = False
        self.syncing = False
        self.undo_stack = []
        self.redo_stack = []
        self.job = None
        self._stroke_active = False
        self._stroke_recorded = False
        self.ink = (255, 215, 130)
        self.paper = (0, 0, 0)
        self.build()
        self.sync()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    def heading(self, text):
        x = QLabel(text)
        x.setObjectName('heading')
        return x

    def button(self, text, fn, primary=False):
        b = QPushButton(text)
        b.clicked.connect(fn)
        b.setObjectName('primary' if primary else '')
        return b

    def combo(self, items):
        x = QComboBox()
        x.addItems(items)
        return x

    def choices(self, pairs):
        box = QComboBox()
        for label, key in pairs:
            box.addItem(label, key)
        return box

    def spin(self, lo, hi, val):
        x = QSpinBox()
        x.setRange(lo, hi)
        x.setValue(val)
        return x

    def double(self, lo, hi, val, step=0.1):
        x = QDoubleSpinBox()
        x.setRange(lo, hi)
        x.setSingleStep(step)
        x.setValue(val)
        return x

    def panel(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(9, 9, 9, 9)
        l.setSpacing(7)
        return (w, l)

    def scroll(self, w):
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setWidget(w)
        s.setFrameShape(QFrame.Shape.NoFrame)
        return s

    def build(self):
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(10, 8, 10, 8)
        self.setCentralWidget(root)
        bar = QHBoxLayout()
        title = QLabel('SYMFORGE  /  NESTIMS')
        title.setStyleSheet('font-size:17px;font-weight:bold;')
        bar.addWidget(title)
        bar.addStretch()
        for name, fn in [('Новый', self.new), ('Открыть', self.open_project), ('Сохранить', self.save), ('Импорт фото', self.import_image), ('Экспорт', self.export)]:
            bar.addWidget(self.button(name, fn, name == 'Экспорт'))
        outer.addLayout(bar)
        split = QSplitter()
        outer.addWidget(split, 1)
        import_panel, ll = self.panel()
        ll.addWidget(self.heading('КОНВЕРТАЦИЯ'))
        ll.addWidget(self.button('Импорт изображения', self.import_image))
        ll.addWidget(self.button('Импорт видео / GIF', self.import_motion))
        form = QFormLayout()
        self.cols = self.spin(12, 300, 120)
        self.rows = self.spin(8, 250, 80)
        self.ramp = QLineEdit(RAMP)
        self.mode = self.choices([('Цветной — детальный', 'detail'), ('Цветной — чёрный фон', 'color'), ('Чёрно-белый', 'mono'), ('Зелёный терминал', 'green'), ('Готовый ASCII-арт', 'reference')])
        self.auto_aspect = QCheckBox()
        self.auto_aspect.setChecked(True)
        self.auto_aspect.toggled.connect(lambda checked: self.rows.setEnabled(not checked))
        self.rows.setEnabled(False)
        self.contrast = self.double(0.1, 3, 1)
        self.brightness = self.double(-1, 1, 0)
        self.invert = QCheckBox()
        self.fit = QCheckBox()
        self.fit.setChecked(True)
        for name, w in [('Режим', self.mode), ('Столбцы', self.cols), ('Автовысота', self.auto_aspect), ('Строки', self.rows)]:
            form.addRow(name, w)
        ll.addLayout(form)
        advanced = QWidget()
        af = QFormLayout(advanced)
        af.setContentsMargins(0, 0, 0, 0)
        for name, w in [('Символы', self.ramp), ('Контраст', self.contrast), ('Яркость', self.brightness), ('Инверсия', self.invert), ('Вписать', self.fit)]:
            af.addRow(name, w)
        more = QPushButton('Дополнительные параметры')
        more.setCheckable(True)
        more.toggled.connect(advanced.setVisible)
        ll.addWidget(more)
        ll.addWidget(advanced)
        advanced.hide()
        self.mode.currentIndexChanged.connect(self.update_mode_controls)
        self.update_mode_controls()
        ll.addWidget(QLabel('Столбцы задают детализацию при импорте. Контраст и яркость можно изменить повторной конвертацией.'))
        ll.itemAt(ll.count() - 1).widget().setWordWrap(True)
        self.reconvert = self.button('Обновить импортированный слой', self.reconvert_image)
        self.reconvert.setEnabled(False)
        self.reconvert.setToolTip('Повторная конвертация последнего импортированного слоя. Другие слои и эффекты сохраняются.')
        ll.addWidget(self.reconvert)
        ll.addStretch()
        left, ll = self.panel()
        ll.addWidget(self.heading('ПРИМЕРЫ'))
        labels = ['Чёрная дыра', 'Океанская волна', 'Пламя', 'Цифровой дождь', 'Звёздное поле', 'Ёлка', 'Роза']
        self.preset = self.choices([('Роза — анимация', 'rose.nsa'), ('Ёлка — анимация', 'christmas_tree.nsa')] +
                                   [(label, 'preset:' + name) for label,name in zip(labels,PRESETS)])
        ll.addWidget(self.preset)
        ll.addWidget(self.button('Открыть пример', self.preset_generate))
        ll.addWidget(self.heading('СЛОИ'))
        self.layer_list = QListWidget()
        self.layer_list.currentRowChanged.connect(self.select_layer)
        ll.addWidget(self.layer_list, 1)
        line = QHBoxLayout()
        line.addWidget(self.button('+', self.add_layer))
        line.addWidget(self.button('−', self.remove_layer))
        line.addWidget(self.button('↑', lambda: self.move_layer(1)))
        line.addWidget(self.button('↓', lambda: self.move_layer(-1)))
        ll.addLayout(line)
        ll.addWidget(self.button('Переименовать', self.rename_layer))
        ll.addWidget(self.button('Добавить фото слоем', self.import_layer))
        split.addWidget(self.scroll(left))
        center, cl = self.panel()
        self.canvas = Canvas()
        self.canvas.clicked.connect(self.paint_cell)
        self.canvas.stroke_started.connect(self.begin_stroke)
        self.canvas.stroke_finished.connect(self.end_stroke)
        self.canvas_hint = QLabel('ПРЕДПРОСМОТР')
        self.canvas_hint.setObjectName('heading')
        cl.addWidget(self.canvas_hint)
        cl.addWidget(self.canvas, 1)
        timeline = QHBoxLayout()
        self.play = self.button('Воспроизвести', self.toggle, True)
        timeline.addWidget(self.play)
        self.time_label = QLabel('0.00 s')
        timeline.addWidget(self.time_label)
        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.valueChanged.connect(self.seek_changed)
        timeline.addWidget(self.seek, 1)
        timeline.addWidget(self.button('В начало', lambda: self.set_time(0)))
        cl.addLayout(timeline)
        split.addWidget(center)
        project_panel, pl = self.panel()
        pl.addWidget(self.heading('НАСТРОЙКИ ПРОЕКТА'))
        form = QFormLayout()
        self.fps = self.spin(1, 60, 24)
        self.duration = self.double(0.1, 120, 5, 0.5)
        self.cw = self.spin(4, 32, 8)
        self.ch = self.spin(4, 48, 12)
        self.glow = self.double(0, 1, 0.35, 0.05)
        self.font = self.combo(['DejaVuSansMono.ttf', 'consola.ttf', 'cour.ttf'])
        self.font.setEditable(True)
        for name, w in [('FPS', self.fps), ('Длительность (с)', self.duration), ('Ширина ячейки', self.cw), ('Высота ячейки', self.ch), ('Свечение', self.glow), ('Шрифт', self.font)]:
            form.addRow(name, w)
        pl.addLayout(form)
        pl.addWidget(self.button('Применить настройки', self.apply_project))
        pl.addWidget(self.button('Цвет холста', self.background_color))
        pl.addStretch()
        effect_panel, rl = self.panel()
        rl.addWidget(self.heading('ЭФФЕКТ СЛОЯ'))
        f = QFormLayout()
        self.visible = QCheckBox()
        self.visible.setChecked(True)
        self.visible.setToolTip('Если отключить, слой будет скрыт.')
        self.opacity = self.double(0, 1, 1, 0.05)
        self.effect = self.choices(list(zip(['Нет', 'Покачивание', 'Волна', 'Мерцание', 'Пульсация', 'Снег', 'Цифровой дождь', 'Вращение', 'Появление'], EFFECTS)))
        self.amount = self.double(0, 10, 1, 0.1)
        self.cycles = self.spin(1, 20, 1)
        for n, w in [('Видимость', self.visible), ('Непрозрачность', self.opacity), ('Эффект', self.effect), ('Сила эффекта', self.amount), ('Циклы', self.cycles)]:
            f.addRow(n, w)
        rl.addLayout(f)
        rl.addWidget(self.button('Применить эффект', self.apply_layer, True))
        hint = QLabel('После применения нажмите «Воспроизвести», чтобы увидеть движение.')
        hint.setWordWrap(True)
        rl.addWidget(hint)
        rl.addStretch()
        brush_panel, rl = self.panel()
        rl.addWidget(self.heading('РЕДАКТОР СИМВОЛОВ'))
        self.brush = self.choices([('Просмотр', 'Inspect'), ('Кисть', 'Paint'), ('Ластик', 'Erase')])
        self.char = QLineEdit('@')
        self.char.setMaxLength(1)
        f = QFormLayout()
        f.addRow('Инструмент', self.brush)
        f.addRow('Символ', self.char)
        rl.addLayout(f)
        rl.addWidget(self.button('Цвет символа', lambda: self.brush_color('ink')))
        rl.addWidget(self.button('Фон ячейки', lambda: self.brush_color('paper')))
        self.info = QLabel('Кисть и ластик работают с исходной сеткой без эффектов. Выберите «Просмотр», чтобы вернуться к анимации.')
        self.info.setWordWrap(True)
        rl.addWidget(self.info)
        rl.addStretch()

        tabs = QTabWidget()
        self.tabs = tabs
        tabs.addTab(self.scroll(import_panel), 'Импорт')
        tabs.addTab(self.scroll(effect_panel), 'Эффект')
        tabs.addTab(self.scroll(brush_panel), 'Кисть')
        tabs.addTab(self.scroll(project_panel), 'Холст')
        help_panel, hl = self.panel()
        for message in ('1. Импортируйте изображение или откройте готовый пример.', '2. Выберите цветной детальный режим для фотографий или готовый ASCII-арт для изображений из символов.', '3. Выберите слой, эффект и нажмите «Применить эффект».', '4. Нажмите «Воспроизвести», затем сохраните или экспортируйте результат.', 'Настройки конвертации применяются кнопкой «Обновить импортированный слой». Размер сетки при этом не меняется.'):
            label = QLabel(message); label.setWordWrap(True); hl.addWidget(label)
        hl.addStretch()
        tabs.addTab(self.scroll(help_panel), '?')
        self.brush.currentIndexChanged.connect(self.brush_changed)
        split.addWidget(tabs)
        split.setChildrenCollapsible(False)
        split.setSizes([205, 650, 310])
        split.setStretchFactor(1, 1)
        menu = self.menuBar().addMenu('Файл')
        edit = self.menuBar().addMenu('Правка')
        helpmenu = self.menuBar().addMenu('Справка')
        for m, name, fn, shortcut in [(menu, 'Новый', self.new, 'Ctrl+N'), (menu, 'Открыть проект', self.open_project, 'Ctrl+O'), (menu, 'Сохранить', self.save, 'Ctrl+S'), (menu, 'Сохранить как', lambda: self.save(True), 'Ctrl+Shift+S'), (menu, 'Импорт видео / GIF', self.import_motion, None), (menu, 'Экспорт', self.export, 'Ctrl+E'), (edit, 'Отменить', self.undo, 'Ctrl+Z'), (edit, 'Повторить', self.redo, 'Ctrl+Y'), (helpmenu, 'О программе', self.about, None)]:
            a = QAction(name, self)
            a.triggered.connect(lambda checked=False, f=fn: f())
            m.addAction(a)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
        self.statusBar().showMessage('Импортируйте изображение или откройте пример.')

    def about(self):
        QMessageBox.information(self, 'О программе', 'Symforge ' + __version__ + '\nРедактор ASCII-символов, слои, эффекты и экспорт.\nРаботает локально.')

    def error(self, exc):
        QMessageBox.critical(self, 'NESTIMS', str(exc))

    def snapshot(self):
        return self.p.to_bytes()

    def remember(self):
        self.undo_stack.append(self.snapshot())
        self.redo_stack.clear()
        while len(self.undo_stack) > 20 or sum(map(len, self.undo_stack)) > 64 * 1024 * 1024:
            self.undo_stack.pop(0)
        self.dirty = True

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.snapshot())
            self.p = Project.from_bytes(self.undo_stack.pop())
            self.clear_source()
            self.dirty = True
            self.sync()

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.snapshot())
            self.p = Project.from_bytes(self.redo_stack.pop())
            self.clear_source()
            self.dirty = True
            self.sync()

    def replace(self, p, path=None, dirty=True):
        try:
            p.validate()
            if self.playing:
                self.toggle()
            self.clear_source()
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.p = p
            self.path = path
            self.dirty = dirty
            self.selected = next((i for i in range(len(p.layers)-1, -1, -1) if p.layers[i].grid.alpha.any()), len(p.layers)-1)
            self.t = 0
            self.sync()
        except Exception as exc:
            self.error(exc)

    def sync(self):
        self.syncing = True
        self.selected = max(0, min(self.selected, len(self.p.layers) - 1))
        p = self.p
        for w, v in [(self.cols, p.cols), (self.rows, p.rows), (self.fps, p.fps), (self.duration, p.duration), (self.cw, p.cell_w), (self.ch, p.cell_h), (self.glow, p.glow)]:
            w.setValue(v)
        self.font.setCurrentText(p.font)
        self.layer_list.clear()
        for l in reversed(p.layers):
            self.layer_list.addItem(('' if l.visible else '[скрыт] ') + l.name)
        self.layer_list.setCurrentRow(len(p.layers) - 1 - self.selected)
        self.sync_layer()
        self.seek.setRange(0, max(0, p.frame_count() - 1))
        self.syncing = False
        self.renderer.invalidate()
        self.set_time(min(self.t, (p.frame_count() - 1) / p.fps))
        self.statusBar().showMessage(f'{p.cols} × {p.rows} символов | {p.size[0]} × {p.size[1]} px | слоёв: {len(p.layers)}')

    def sync_layer(self):
        l = self.p.layers[self.selected]
        self.visible.setChecked(l.visible)
        self.opacity.setValue(l.opacity)
        self.effect.setCurrentIndex(self.effect.findData(l.effect.kind))
        self.reconvert.setEnabled(self.source_image is not None and l.grid is self.source_grid)
        self.amount.setValue(l.effect.amount)
        self.cycles.setValue(l.effect.cycles)

    def select_layer(self, row):
        if not self.syncing and row >= 0:
            self.selected = len(self.p.layers) - 1 - row
            self.sync_layer()
            if self.brush.currentData() != 'Inspect':
                self.render()

    def preview_project(self):
        # Brush coordinates must correspond to the visible, untransformed grid.
        if self.brush.currentData() == 'Inspect':
            return self.p
        return replace(self.p, glow=0., layers=[replace(l,effect=Effect()) for l in self.p.layers])

    def brush_changed(self, *_):
        if self.syncing:
            return
        if self.brush.currentData() != 'Inspect' and self.playing:
            self.toggle()
        self.render()

    def begin_stroke(self):
        self._stroke_active = True
        self._stroke_recorded = False

    def end_stroke(self):
        self._stroke_active = False
        self._stroke_recorded = False

    def render(self):
        try:
            self.canvas_hint.setText('ПРЕДПРОСМОТР' if self.brush.currentData() == 'Inspect' else 'РЕДАКТИРОВАНИЕ  /  БЕЗ ЭФФЕКТОВ')
            self.canvas.set_image(self.renderer.render(self.preview_project(), self.t), self.p.cols, self.p.rows)
        except Exception as exc:
            self.playing = False
            self.play.setText('Воспроизвести')
            self.error(exc)

    def set_time(self, t):
        self.t = max(0, min(t, (self.p.frame_count() - 1) / self.p.fps))
        self.anchor = self.t
        self.clock = time.monotonic()
        self.seek.blockSignals(True)
        self.seek.setValue(round(self.t * self.p.fps))
        self.seek.blockSignals(False)
        self.time_label.setText(f'{self.t:05.2f} s / {self.p.duration:.2f}')
        self.render()

    def seek_changed(self, v):
        if not self.syncing:
            self.set_time(v / self.p.fps)

    def toggle(self):
        if not self.playing and self.brush.currentData() != 'Inspect':
            self.brush.setCurrentIndex(self.brush.findData('Inspect'))
        self.playing = not self.playing
        self.anchor = self.t
        self.clock = time.monotonic()
        self.play.setText('Пауза' if self.playing else 'Воспроизвести')

    def tick(self):
        if not self.playing:
            return
        t = (self.anchor + time.monotonic() - self.clock) % self.p.duration
        frame = min(self.p.frame_count()-1,int(t * self.p.fps))
        target = frame / self.p.fps
        if abs(target - self.t) > 1e-06:
            self.t = target
            self.seek.blockSignals(True)
            self.seek.setValue(frame)
            self.seek.blockSignals(False)
            self.time_label.setText(f'{self.t:05.2f} s / {self.p.duration:.2f}')
            if any(l.visible and l.opacity>0 and (l.frames or (l.effect.kind!='none' and l.effect.amount)) for l in self.p.layers):
                self.render()

    def confirm_discard(self):
        if not self.dirty:
            return True
        dialog = QMessageBox(self)
        dialog.setWindowTitle('Несохранённые изменения')
        dialog.setText('Сохранить изменения в текущем проекте?')
        save = dialog.addButton('Сохранить', QMessageBox.ButtonRole.AcceptRole)
        discard = dialog.addButton('Не сохранять', QMessageBox.ButtonRole.DestructiveRole)
        no = dialog.addButton('Отмена', QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(save)
        dialog.exec()
        if dialog.clickedButton() is save:
            return self.save()
        return dialog.clickedButton() is discard

    def dimensions(self):
        return (self.cols.value(), self.rows.value())

    def new(self):
        if self.confirm_discard():
            try:
                c, r = self.dimensions()
                self.replace(Project(c, r, cell_w=self.cw.value(), cell_h=self.ch.value(), font=self.font.currentText(), layers=[Layer('Слой 1', Grid.blank(c, r))]))
            except Exception as exc:
                self.error(exc)

    def preset_generate(self):
        if self.confirm_discard():
            try:
                name = self.preset.currentData()
                if name.startswith('preset:'):
                    self.replace(generate(name.split(':',1)[1], *self.dimensions()))
                else:
                    root = Path(__file__).resolve().parent.parent
                    self.replace(Project.load(root / 'examples' / name))
            except Exception as exc:
                self.error(exc)

    def update_mode_controls(self, *_):
        reference = self.mode.currentData() == 'reference'
        self.ramp.setEnabled(not reference)
        self.invert.setEnabled(not reference)

    def settings(self):
        return dict(ramp=self.ramp.text(), mode=self.mode.currentData(), contrast=self.contrast.value(), brightness=self.brightness.value(), invert=self.invert.isChecked(), fit=self.fit.isChecked(), cell_w=self.cw.value(), cell_h=self.ch.value(), font=self.font.currentText())

    def clear_source(self):
        self.source_image = None
        self.source_grid = None

    def convert_image(self, image, c, r, settings=None):
        settings = self.settings() if settings is None else settings
        return convert(image, c, r, **settings)

    def reconvert_image(self):
        layer = self.p.layers[self.selected]
        if self.source_image is None or layer.grid is not self.source_grid:
            return
        try:
            settings = self.settings()
            settings.update(cell_w=self.p.cell_w, cell_h=self.p.cell_h, font=self.p.font)
            g = self.convert_image(self.source_image, self.p.cols, self.p.rows, settings)
            self.remember()
            layer.grid = g
            self.source_grid = g
            self.sync()
        except Exception as exc:
            self.error(exc)

    def import_image(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Импорт фото', '', 'Изображения (*.png *.jpg *.jpeg *.webp *.bmp *.tiff)')
        if not path or not self.confirm_discard():
            return
        try:
            c, r = self.dimensions()
            with Image.open(path) as im:
                if self.auto_aspect.isChecked():
                    c, r = image_dimensions(im, c, self.cw.value(), self.ch.value())
                g = self.convert_image(im, c, r)
                source = im.copy()
            p = Project(c, r, cell_w=self.cw.value(), cell_h=self.ch.value(), font=self.font.currentText(), layers=[Layer(Path(path).stem, g)])
            p.validate()
            self.replace(p)
            self.source_image, self.source_grid = source, g
            self.sync_layer()
        except Exception as exc:
            self.error(exc)

    def import_layer(self):
        if len(self.p.layers) >= MAX_LAYERS:
            return
        path, _ = QFileDialog.getOpenFileName(self, 'Добавить фото слоем', '', 'Изображения (*.png *.jpg *.jpeg *.webp *.bmp *.tiff)')
        if not path:
            return
        try:
            with Image.open(path) as im:
                settings = self.settings()
                settings.update(cell_w=self.p.cell_w, cell_h=self.p.cell_h, font=self.p.font)
                g = self.convert_image(im, self.p.cols, self.p.rows, settings)
                source = im.copy()
            layer = Layer(Path(path).stem, g)
            replace(self.p,layers=[*self.p.layers,layer]).validate()
            self.remember()
            self.p.layers.append(layer)
            self.source_image, self.source_grid = source, g
            self.selected = len(self.p.layers) - 1
            self.sync()
        except Exception as exc:
            self.error(exc)

    def import_motion(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Импорт GIF или видео', '', 'Видео и GIF (*.gif *.mp4 *.avi *.mov *.mkv *.webm)')
        if not path or not self.confirm_discard():
            return
        c, r = self.dimensions()
        settings = self.settings()
        fps = self.fps.value()
        auto = self.auto_aspect.isChecked()

        def work(progress, cancel):
            f = import_gif if Path(path).suffix.lower() == '.gif' else import_video
            cols, rows = motion_dimensions(path,c,settings['cell_w'],settings['cell_h']) if auto else (c,r)
            l = f(path, cols, rows, sample_fps=min(12, fps), progress=progress, cancel=cancel, **settings)
            p = Project(cols, rows, cell_w=settings['cell_w'], cell_h=settings['cell_h'], font=settings['font'], fps=fps, duration=max(.1, min(120., len(l.frames) / l.source_fps)), layers=[l])
            p.validate()
            return p
        self.run_job(work, lambda p: self.replace(p), 'Импорт видео (до 240 кадров)', True)

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Открыть проект', '', 'Проект NESTIMS (*.nsa)')
        if path and self.confirm_discard():
            try:
                self.replace(Project.load(path), path, False)
            except Exception as exc:
                self.error(exc)

    def save(self, as_new=False):
        path = self.path
        if as_new or not path:
            path, _ = QFileDialog.getSaveFileName(self, 'Сохранить проект', '', 'Проект NESTIMS (*.nsa)')
        if not path:
            return False
        if not path.lower().endswith('.nsa'):
            path += '.nsa'
        try:
            self.p.save(path)
            self.path = path
            self.dirty = False
            self.statusBar().showMessage('Сохранено: ' + path, 4000)
            return True
        except Exception as exc:
            self.error(exc)
            return False

    def add_layer(self):
        if len(self.p.layers) >= MAX_LAYERS:
            return
        try:
            layer = Layer(f'Слой {len(self.p.layers) + 1}', Grid.blank(self.p.cols, self.p.rows))
            replace(self.p,layers=[*self.p.layers,layer]).validate()
            self.remember()
            self.p.layers.append(layer)
            self.selected = len(self.p.layers) - 1
            self.sync()
        except Exception as exc:
            self.error(exc)

    def remove_layer(self):
        if len(self.p.layers) <= 1:
            return
        self.remember()
        removed = self.p.layers.pop(self.selected)
        if removed.grid is self.source_grid:
            self.clear_source()
        self.sync()

    def move_layer(self, d):
        j = self.selected + d
        if 0 <= j < len(self.p.layers):
            self.remember()
            self.p.layers[j], self.p.layers[self.selected] = (self.p.layers[self.selected], self.p.layers[j])
            self.selected = j
            self.sync()

    def rename_layer(self):
        name, ok = QInputDialog.getText(self, 'Переименовать', 'Имя слоя', text=self.p.layers[self.selected].name)
        if ok and name.strip():
            self.remember()
            self.p.layers[self.selected].name = name.strip()
            self.sync()

    def apply_project(self):
        vals = (self.fps.value(), self.duration.value(), self.cw.value(), self.ch.value(), self.glow.value(), self.font.currentText())
        keys = ('fps', 'duration', 'cell_w', 'cell_h', 'glow', 'font')
        try:
            proposed = replace(self.p, **dict(zip(keys,vals)))
            proposed.validate()
            self.remember()
            self.p = proposed
            self.sync()
        except Exception as exc:
            self.error(exc)

    def apply_layer(self):
        self.remember()
        l = self.p.layers[self.selected]
        l.visible = self.visible.isChecked()
        l.opacity = self.opacity.value()
        l.effect = Effect(self.effect.currentData(), self.amount.value(), self.cycles.value())
        self.sync()

    def brush_color(self, which):
        color = QColorDialog.getColor(QColor(*getattr(self, which)), self)
        if color.isValid():
            setattr(self, which, (color.red(), color.green(), color.blue()))

    def background_color(self):
        color = QColorDialog.getColor(QColor(*self.p.background), self)
        if color.isValid():
            self.remember()
            self.p.background = (color.red(), color.green(), color.blue())
            self.sync()

    def paint_cell(self, c, r):
        l = self.p.layers[self.selected]
        g = l.at(self.t)
        tool = self.brush.currentData()
        if tool != 'Inspect':
            if not l.visible or l.opacity<=0:
                self.statusBar().showMessage('Сначала сделайте слой видимым.', 3000)
                return
            if self.playing:
                self.toggle()
            ch = self.char.text() or ' '
            if tool == 'Paint' and not (len(ch)==1 and 32<=ord(ch)<=126):
                self.statusBar().showMessage('Введите печатный ASCII-символ.', 3000)
                return
            if not self._stroke_active or not self._stroke_recorded:
                self.remember()
                self._stroke_recorded = True
            if tool == 'Erase':
                g.alpha[r, c] = 0
            else:
                g.chars[r, c] = ord(ch)
                g.fg[r, c] = self.ink
                g.bg[r, c] = self.paper
                g.alpha[r, c] = 255
            self.renderer.invalidate()
            self.render()
        self.info.setText(f'Ячейка ({c}, {r}) = {chr(g.chars[r, c])!r}\nRGB {tuple(map(int, g.fg[r, c]))}')

    def export(self):
        path, fmt = QFileDialog.getSaveFileName(self, 'Экспорт ASCII-арта', '', 'Изображение PNG (*.png);;Анимация GIF (*.gif);;Видео MP4 (*.mp4);;Векторный ASCII SVG (*.svg);;Текст TXT (*.txt);;Скрипт Python (*.py)')
        if not path:
            return
        suffix = fmt.split('*.')[-1].split(')')[0]
        ext = '.' + suffix
        if not path.lower().endswith(ext):
            path += ext
        try:
            if ext in ('.gif', '.mp4'):
                p = Project.from_bytes(self.snapshot())
                self.run_job(lambda progress, cancel: export_animation(p, path, progress, cancel), lambda _: self.statusBar().showMessage('Экспортировано: ' + path, 5000), 'Экспорт анимации', True)
                return
            if ext == '.py':
                export_python(self.p, path)
            else:
                {'.png': export_png, '.svg': export_svg, '.txt': export_txt}[ext](self.p, path, self.t)
            self.statusBar().showMessage('Экспортировано: ' + path, 5000)
        except Exception as exc:
            self.error(exc)

    def run_job(self, fn, done, label, cancellable):
        if self.job is not None:
            return
        if self.playing:
            self.toggle()
        dialog = QProgressDialog(label, 'Отмена' if cancellable else '', 0, 0, self)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        if not cancellable:
            dialog.setCancelButton(None)
        job = Job(fn, self)
        self.job = job
        self.job_dialog = dialog
        self.job_done = done
        job.progress.connect(self.job_progress, Qt.ConnectionType.QueuedConnection)
        job.success.connect(self.job_success, Qt.ConnectionType.QueuedConnection)
        job.failure.connect(self.job_failure, Qt.ConnectionType.QueuedConnection)
        dialog.canceled.connect(job.requestInterruption)
        job.finished.connect(self.job_cleanup, Qt.ConnectionType.QueuedConnection)
        dialog.show()
        job.start()

    @Slot(int, int)
    def job_progress(self, i, n):
        self.job_dialog.setMaximum(n)
        self.job_dialog.setValue(i)

    @Slot(object)
    def job_success(self, result):
        self.job_dialog.close()
        self.job_done(result)

    @Slot(str)
    def job_failure(self, msg):
        self.job_dialog.close()
        if 'cancelled' in msg.lower():
            self.statusBar().showMessage(msg, 5000)
        else:
            self.error(msg)

    @Slot()
    def job_cleanup(self):
        job = self.job
        self.job = None
        job.deleteLater()
        self.job_dialog.deleteLater()

    def closeEvent(self, event):
        if self.job is not None:
            self.statusBar().showMessage('Завершите или отмените текущую операцию.')
            event.ignore()
            return
        if self.confirm_discard():
            event.accept()
        else:
            event.ignore()

def run():
    app = QApplication.instance() or QApplication([])
    app.setApplicationName('Symforge')
    window = Window()
    window.show()
    return app.exec()
