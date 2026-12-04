import base64
import subprocess
import sys
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
import pytest
from PIL import Image
from studio.model import Grid, Layer, Project, Effect
from studio.converter import convert, reference_ascii, import_gif, import_video
from studio.procedural import generate, PRESETS
from studio.render import Renderer, EFFECTS
from studio.export import export_png, export_txt, export_svg, export_animation, export_python

@pytest.mark.parametrize('name', PRESETS)
def test_presets_roundtrip_and_loop(name):
    p=generate(name,40,30)
    q=Project.from_bytes(p.to_bytes())
    assert len(p.layers)==len(q.layers)
    for a,b in zip(p.layers,q.layers):
        np.testing.assert_array_equal(a.grid.chars,b.grid.chars)
        np.testing.assert_array_equal(a.grid.fg,b.grid.fg)
    r=Renderer()
    assert r.render(q,0).size==q.size
    assert r.render(q,0).tobytes()==r.render(q,q.duration).tobytes()

@pytest.mark.parametrize('kind',EFFECTS)
def test_effects(kind):
    g=Grid.blank(20,15);g.alpha[3:9,4:15]=255;g.chars[:]=64;g.fg[:]=(250,160,50)
    p=Project(20,15,layers=[Layer('test',g,effect=Effect(kind,2))]);r=Renderer()
    a=r.render(p,0);b=r.render(p,1.25 if kind=="reveal" else .8);assert a.size==b.size
    if kind!='none':assert a.tobytes()!=b.tobytes()
    assert a.tobytes()==r.render(p,p.duration).tobytes()

def test_image_conversion_and_alpha():
    im=Image.new('RGBA',(40,20),(200,110,40,255)); im.putpixel((0,0),(0,0,0,0))
    g=convert(im,40,20,fit=False);assert g.alpha[0,0]==0
    assert tuple(g.fg[10,10])==(200,110,40)
    assert reference_ascii(im,40,20).chars.shape==(20,40)
    with pytest.raises(ValueError):convert(im,40,20,ramp='☃')

def test_edit_invalidate_and_layering():
    p=generate('Rose',32,24);r=Renderer();a=r.render(p).tobytes();g=p.layers[-1].grid
    g.alpha[:]=255;g.bg[:]=(10,30,90);r.invalidate();assert a!=r.render(p).tobytes()
    p.layers[-1].visible=False;assert a!=r.render(p).tobytes()

def test_invalid_grid():
    with pytest.raises(ValueError):Grid.blank(1000,1000)
    p=generate('Flame',20,20);p.layers[0].grid.chars[0,0]=0
    with pytest.raises(ValueError):p.to_bytes()

def test_exports(tmp_path):
    p=generate('Rose',24,16)
    p.save(tmp_path/'a.nsa');assert Project.load(tmp_path/'a.nsa').size==p.size
    export_png(p,tmp_path/'a.png');assert Image.open(tmp_path/'a.png').size==p.size
    export_txt(p,tmp_path/'a.txt');assert len((tmp_path/'a.txt').read_text().splitlines())==p.rows
    export_svg(p,tmp_path/'a.svg');assert ET.parse(tmp_path/'a.svg').getroot().tag.endswith('svg')
    export_python(p,tmp_path/'a.py');code=(tmp_path/'a.py').read_text();compile(code,'a.py','exec')

    prefix=code.split('with tempfile.TemporaryDirectory()')[0]
    ns={};exec(prefix,ns);(tmp_path/'engine.zip').write_bytes(base64.b85decode(ns['ENGINE']))
    script='import sys,base64;sys.path.insert(0,"engine.zip");from studio.model import Project;from studio.render import Renderer;p=Project.from_bytes(base64.b85decode('+repr(ns['PROJECT'])+'));assert Renderer().render(p).size==p.size'
    subprocess.run([sys.executable,'-c',script],cwd=tmp_path,check=True)

@pytest.mark.parametrize('ext',['gif','mp4'])
def test_animation_export_and_reimport(tmp_path,ext):
    p=generate('Ocean wave',16,12);p.fps=6;p.duration=.5
    path=tmp_path/f'anim.{ext}';export_animation(p,path);assert path.stat().st_size>100
    if ext=='gif':
        with Image.open(path) as im:assert im.n_frames>=2
        layer=import_gif(path,16,12,sample_fps=6)
    else:layer=import_video(path,16,12,sample_fps=6)
    assert len(layer.frames)>=2

def test_cancel_export(tmp_path):
    p=generate('Flame',20,20)
    with pytest.raises(InterruptedError):export_animation(p,tmp_path/'cancel.mp4',cancel=lambda:True)
    assert not list(tmp_path.iterdir())

def test_examples():
    for path in (Path(__file__).parent.parent/'examples').glob('*.nsa'):
        p=Project.load(path);assert len(p.layers)>=2;assert Renderer().render(p).size==p.size


def test_detailed_color_on_light_background():
    from PIL import ImageDraw
    from studio.converter import image_dimensions
    im=Image.new('RGB',(480,240),'white')
    ImageDraw.Draw(im).ellipse((100,25,380,215),fill=(215,35,55))
    c,r=image_dimensions(im,100)
    assert (c,r)==(100,33)
    g=convert(im,c,r,mode='detail')
    p=Project(c,r,layers=[Layer('image',g)])
    out=np.asarray(Renderer().render(p))
    center=out[out.shape[0]//2,out.shape[1]//2]
    assert int(center[0])-int(center[1])>90
    assert out[:30,:30].mean()>170
    assert np.unique(g.chars).size>2
    assert np.array_equal(g.chars,convert(im,c,r,mode='detail').chars)


def test_detail_transparency_and_dark_background():
    im=Image.new('RGBA',(240,240),(0,0,0,0))
    from PIL import ImageDraw
    ImageDraw.Draw(im).rectangle((60,60,180,180),fill=(0,160,50,255))
    g=convert(im,30,20,mode='detail')
    assert g.alpha[0,0]==0 and g.alpha[10,15]==255
    black=convert(Image.new('RGB',(100,100)),20,20,mode='detail',fit=False)
    assert np.all(black.chars==32)
    assert np.asarray(Renderer().render(Project(20,20,layers=[Layer('black',black)]))).max()==0
