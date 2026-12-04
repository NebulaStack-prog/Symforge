from __future__ import annotations
from dataclasses import dataclass, field
import base64
import io
import json
from pathlib import Path
import zipfile
import numpy as np

MAX_CELLS = 100_000
MAX_LAYERS = 24
MAX_FRAMES = 240
MAX_PROJECT_BYTES = 192 * 1024 * 1024

@dataclass
class Grid:
    chars: np.ndarray
    fg: np.ndarray
    bg: np.ndarray
    alpha: np.ndarray

    @classmethod
    def blank(cls, cols: int, rows: int) -> Grid:
        if not (1 <= cols and 1 <= rows and cols * rows <= MAX_CELLS):
            raise ValueError('Invalid grid dimensions')
        return cls(np.full((rows, cols), 32, np.uint8), np.zeros((rows, cols, 3), np.uint8),
                   np.zeros((rows, cols, 3), np.uint8), np.zeros((rows, cols), np.uint8))

    def copy(self) -> Grid:
        return Grid(*(a.copy() for a in (self.chars, self.fg, self.bg, self.alpha)))

    def validate(self, shape):
        for a, s in zip((self.chars, self.fg, self.bg, self.alpha), (shape, (*shape, 3), (*shape, 3), shape)):
            if a.shape != s or a.dtype != np.uint8:
                raise ValueError('Invalid layer array')
        if np.any((self.chars < 32) | (self.chars > 126)):
            raise ValueError('Only printable ASCII is supported')

@dataclass
class Effect:
    kind: str = 'none'
    amount: float = 1.0
    cycles: int = 1

@dataclass
class Layer:
    name: str
    grid: Grid
    visible: bool = True
    opacity: float = 1.0
    effect: Effect = field(default_factory=Effect)
    frames: list[Grid] = field(default_factory=list)
    source_fps: float = 12.0

    def at(self, t: float) -> Grid:
        if not self.frames:
            return self.grid
        return self.frames[int(max(0, t) * self.source_fps) % len(self.frames)]

@dataclass
class Project:
    cols: int = 120
    rows: int = 80
    cell_w: int = 8
    cell_h: int = 12
    fps: int = 24
    duration: float = 5.0
    glow: float = 0.0
    font: str = 'DejaVuSansMono.ttf'
    background: tuple[int, int, int] = (0, 0, 0)
    layers: list[Layer] = field(default_factory=list)

    def validate(self):
        if not (1 <= self.cols and 1 <= self.rows and self.cols * self.rows <= MAX_CELLS):
            raise ValueError('Invalid project size')
        if not (4 <= self.cell_w <= 32 and 4 <= self.cell_h <= 48 and self.cols*self.rows*self.cell_w*self.cell_h <= 12_000_000):
            raise ValueError('Canvas exceeds pixel limit')
        if not (1 <= self.fps <= 60 and 0.1 <= self.duration <= 120 and 0 <= self.glow <= 1):
            raise ValueError('Invalid timeline or glow')
        if len(self.background) != 3 or any(not isinstance(x,int) or not 0 <= x <= 255 for x in self.background):
            raise ValueError('Invalid background')
        if not 1 <= len(self.layers) <= MAX_LAYERS:
            raise ValueError('Invalid layer count')
        if sum(1+len(l.frames) for l in self.layers)*self.cols*self.rows*8 > MAX_PROJECT_BYTES:
            raise ValueError('Project memory limit exceeded')
        for l in self.layers:
            if not (0 <= l.opacity <= 1 and 0 < l.source_fps <= 60 and len(l.frames) <= MAX_FRAMES):
                raise ValueError('Invalid layer properties')
            if l.effect.kind not in ('none','sway','wave','twinkle','pulse','snow','rain','rotate','reveal') or not (0 <= l.effect.amount <= 10 and 1 <= l.effect.cycles <= 20):
                raise ValueError('Invalid effect')
            for g in [l.grid, *l.frames]:
                g.validate((self.rows, self.cols))

    @property
    def size(self):
        return self.cols*self.cell_w, self.rows*self.cell_h

    def frame_count(self):
        return max(1, round(self.duration*self.fps))

    def to_bytes(self):
        self.validate()
        meta = {k:getattr(self,k) for k in ('cols','rows','cell_w','cell_h','fps','duration','glow','font','background')}
        meta.update(version=1, layers=[])
        out = io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for i,l in enumerate(self.layers):
                meta['layers'].append(dict(name=l.name,visible=l.visible,opacity=l.opacity,effect=vars(l.effect),source_fps=l.source_fps,frames=len(l.frames)))
                for j,g in enumerate([l.grid,*l.frames]):

                    z.writestr(f'{i}/{j}.bin',b''.join(a.tobytes() for a in (g.chars,g.fg,g.bg,g.alpha)))
            z.writestr('project.json',json.dumps(meta,ensure_ascii=False))
        return out.getvalue()

    @classmethod
    def from_bytes(cls,data):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_PROJECT_BYTES+1_000_000:
                raise ValueError('Project too large')
            meta=json.loads(z.read('project.json'))
            if meta.pop('version') != 1: raise ValueError('Unsupported version')
            layers=meta.pop('layers'); p=cls(**meta)
            n=p.cols*p.rows; shape=(p.rows,p.cols)
            if not (1<=p.cols and 1<=p.rows and n<=MAX_CELLS and 1<=len(layers)<=MAX_LAYERS): raise ValueError('Invalid project')
            for i,l in enumerate(layers):
                count=l.pop('frames'); effect=Effect(**l.pop('effect'))
                if not 0<=count<=MAX_FRAMES: raise ValueError('Too many frames')
                grids=[]
                for j in range(count+1):
                    raw=z.read(f'{i}/{j}.bin')
                    if len(raw)!=8*n: raise ValueError('Invalid grid length')
                    a=np.frombuffer(raw,dtype=np.uint8)
                    grids.append(Grid(a[:n].reshape(shape).copy(),a[n:4*n].reshape(*shape,3).copy(),a[4*n:7*n].reshape(*shape,3).copy(),a[7*n:].reshape(shape).copy()))
                p.layers.append(Layer(grid=grids[0],frames=grids[1:],effect=effect,**l))
            p.validate(); return p

    def save(self,path):
        path=Path(path); tmp=path.with_name(path.name+'.tmp'); tmp.write_bytes(self.to_bytes()); tmp.replace(path)

    @classmethod
    def load(cls,path):
        return cls.from_bytes(Path(path).read_bytes())
