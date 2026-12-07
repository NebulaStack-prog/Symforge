from __future__ import annotations
import base64, html, io, json, subprocess, zipfile
from pathlib import Path
import numpy as np
from .render import Renderer

def export_png(p,path,t=0): Renderer().render(p,t).save(path)

def export_txt(p,path,t=0):
    chars=np.full((p.rows,p.cols),32,np.uint8)
    for l in p.layers:
        if l.visible and l.opacity>0:
            g=l.at(t); mask=g.alpha>0; chars[mask]=g.chars[mask]
    Path(path).write_text('\n'.join(bytes(row).decode('ascii') for row in chars)+'\n',encoding='utf-8')

def export_svg(p,path,t=0):
    w,h=p.size; cw,ch=p.cell_w,p.cell_h
    rgb=lambda x: '#'+''.join(f'{int(v):02x}' for v in x)
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',f'<rect width="100%" height="100%" fill="{rgb(p.background)}"/>']
    for l in p.layers:
        if not l.visible or l.opacity<=0: continue
        g=l.at(t); parts.append(f'<g opacity="{l.opacity}" font-family="monospace" font-size="{ch*.84}" text-anchor="middle" dominant-baseline="central">')
        for r,c in zip(*np.nonzero(g.alpha)):
            x,y=int(c)*cw,int(r)*ch; opacity=int(g.alpha[r,c])/255
            parts.append(f'<g opacity="{opacity:.3f}"><rect x="{x}" y="{y}" width="{cw}" height="{ch}" fill="{rgb(g.bg[r,c])}"/>')
            char=chr(g.chars[r,c]);
            if char!=' ': parts.append(f'<text x="{x+cw/2}" y="{y+ch/2}" fill="{rgb(g.fg[r,c])}">{html.escape(char)}</text>')
            parts.append('</g>')
        parts.append('</g>')
    Path(path).write_text('\n'.join(parts+['</svg>']),encoding='utf-8')

def export_animation(p,path,progress=lambda n,total:None,cancel=lambda:False):
    import imageio_ffmpeg
    path=Path(path); ext=path.suffix.lower(); w,h=p.size
    if ext not in ('.gif','.mp4'): raise ValueError('Use GIF or MP4')
    tmp=path.with_name(path.stem+'.partial'+ext)
    cmd=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r',str(p.fps),'-i','-']
    if ext=='.mp4': cmd+=['-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart']
    else: cmd+=['-filter_complex','[0:v]split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1:dither=sierra2_4a','-loop','0']
    cmd+=[str(tmp)]; renderer=Renderer(); import tempfile
    with tempfile.TemporaryFile() as err:
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=err,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for i in range(p.frame_count()):
                if cancel(): raise InterruptedError('Export cancelled')
                proc.stdin.write(renderer.render(p,i/p.fps).tobytes()); progress(i+1,p.frame_count())
            proc.stdin.close(); code=proc.wait()
            if code: err.seek(0); raise RuntimeError(err.read().decode(errors='replace')[-2000:])
            tmp.replace(path)
        except BaseException:
            if proc.poll() is None: proc.kill()
            if proc.stdin and not proc.stdin.closed: proc.stdin.close()
            proc.wait(); tmp.unlink(missing_ok=True); raise

def export_python(p,path):
    buf=io.BytesIO(); root=Path(__file__).parent
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ('__init__.py','model.py','render.py'): z.write(root/name,'studio/'+name)
    engine=base64.b85encode(buf.getvalue()).decode('ascii'); data=base64.b85encode(p.to_bytes()).decode('ascii')
    template='''import base64, tempfile, sys, time\nfrom pathlib import Path\nimport tkinter as tk\nfrom PIL import ImageTk\nENGINE = {engine!r}\nPROJECT = {data!r}\nwith tempfile.TemporaryDirectory() as temp:\n    archive = Path(temp) / "engine.zip"\n    archive.write_bytes(base64.b85decode(ENGINE))\n    sys.path.insert(0, str(archive))\n    from studio.model import Project\n    from studio.render import Renderer\n    p = Project.from_bytes(base64.b85decode(PROJECT))\n    renderer = Renderer()\n    root = tk.Tk()\n    root.title("Symforge ASCII Art")\n    label = tk.Label(root, bg="black")\n    label.pack(fill="both", expand=True)\n    start = time.monotonic()\n    paused = [False, 0.0]\n    def toggle(event=None):\n        global start\n        if paused[0]: start = time.monotonic() - paused[1]\n        else: paused[1] = time.monotonic() - start\n        paused[0] = not paused[0]\n    def tick():\n        t = paused[1] if paused[0] else time.monotonic()-start\n        image = renderer.render(p, t % p.duration)\n        image.thumbnail((max(1,root.winfo_width()),max(1,root.winfo_height())))\n        label.image = ImageTk.PhotoImage(image)\n        label.configure(image=label.image)\n        root.after(max(1,round(1000/p.fps)), tick)\n    root.geometry(f"{{min(1100,p.size[0])}}x{{min(800,p.size[1])}}")\n    root.bind("<Escape>", lambda e: root.destroy())\n    root.bind("<space>", toggle)\n    root.after(100,tick)\n    root.mainloop()\n'''
    Path(path).write_text(template.format(engine=engine,data=data),encoding='utf-8')
