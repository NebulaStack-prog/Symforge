from __future__ import annotations
from functools import lru_cache
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops
from .model import Project, Grid

EFFECTS=('none','sway','wave','twinkle','pulse','snow','rain','rotate','reveal')

@lru_cache(maxsize=12)
def glyph_atlas(font, w, h):

    candidates=(font,'DejaVuSansMono.ttf','consola.ttf','cour.ttf')
    f=None
    for name in candidates:
        try: f=ImageFont.truetype(name,h); break
        except OSError: continue
    if f is None: f=ImageFont.load_default()
    masks=np.zeros((95,h,w),np.uint8)
    for i in range(95):
        if i==0: continue
        char=chr(i+32); box=f.getbbox(char); gw=max(1,box[2]-box[0]); gh=max(1,box[3]-box[1]); im=Image.new('L',(gw,gh)); ImageDraw.Draw(im).text((-box[0],-box[1]),char,font=f,fill=255)
        factor=min(1.,max(1,w-1)/gw,max(1,h-2)/gh)
        if factor<1: im=im.resize((max(1,round(gw*factor)),max(1,round(gh*factor))),Image.Resampling.LANCZOS)
        target=Image.new('L',(w,h)); target.paste(im,((w-im.width)//2,(h-im.height)//2)); masks[i]=np.asarray(target)
    return masks

def raster(grid: Grid, font, w, h):
    rows,cols=grid.chars.shape; atlas=glyph_atlas(font,w,h); out=np.empty((rows*h,cols*w,4),np.uint8)

    chunk=max(1,400_000//(cols*w*h))
    for start in range(0,rows,chunk):
        end=min(rows,start+chunk); mask=atlas[grid.chars[start:end]-32].astype(np.uint16)[...,None]
        fg=grid.fg[start:end,:,None,None,:].astype(np.uint16); bg=grid.bg[start:end,:,None,None,:].astype(np.uint16)
        rgb=((fg*mask+bg*(255-mask)+127)//255).astype(np.uint8)
        out[start*h:end*h,:,:3]=rgb.transpose(0,2,1,3,4).reshape((end-start)*h,cols*w,3)
        out[start*h:end*h,:,3]=np.repeat(np.repeat(grid.alpha[start:end],h,axis=0),w,axis=1)
    return Image.fromarray(out,'RGBA')

class Renderer:
    def __init__(self): self._cache={}
    def invalidate(self): self._cache.clear()
    def _base(self,grid,p):
        key=(id(grid),p.font,p.cell_w,p.cell_h)
        entry=self._cache.get(key)
        if entry is None or entry[0] is not grid:
            while self._cache and (len(self._cache)>=12 or sum(v[1].width*v[1].height*4 for v in self._cache.values())+p.size[0]*p.size[1]*4>96*1024*1024):
                self._cache.pop(next(iter(self._cache)))
            entry=(grid,raster(grid,p.font,p.cell_w,p.cell_h)); self._cache[key]=entry
        return entry[1]
    def render(self,p:Project,t=0.):
        size=p.size; w,h=size; phase=2*math.pi*(t%p.duration)/p.duration
        frame=Image.new('RGBA',size,(*p.background,255))
        for index,l in enumerate(p.layers):
            if not l.visible or l.opacity<=0: continue
            base=self._base(l.at(t),p); e=l.effect; a=e.amount; ph=phase*e.cycles; kind=e.kind
            layer=base
            if kind in ('sway','wave') and a:
                layer=Image.new('RGBA',size)
                for y in range(0,h,p.cell_h):
                    f=1-y/max(1,h-p.cell_h)
                    dx=round(a*p.cell_w*(f**1.4*math.sin(ph+.2*f) if kind=='sway' else math.sin(ph+f*7)))
                    strip=base.crop((0,y,w,min(h,y+p.cell_h))); layer.paste(strip,(dx,y))
            elif kind in ('pulse','twinkle') and a:

                strength=min(.9,a*.35)
                if kind=='pulse':
                    gain=1+strength*math.sin(ph)
                    layer=base.point([min(255,round(v*gain)) for v in range(256)]*3+list(range(256)))
                else:
                    yy,xx=np.ogrid[:p.rows,:p.cols]
                    field=(127.5+127.5*np.sin(ph+(xx*1.71+yy*2.39+index)%6.283)).astype(np.uint8)
                    mask=Image.fromarray(field,'L').resize(size,Image.Resampling.NEAREST)
                    dark=base.point([round(v*(1-strength)) for v in range(256)]*3+list(range(256)))
                    bright=base.point([min(255,round(v*(1+strength))) for v in range(256)]*3+list(range(256)))
                    layer=Image.composite(bright,dark,mask)
            elif kind=='rotate' and a: layer=base.rotate(a*4*math.sin(ph),Image.Resampling.BICUBIC)
            elif kind=='reveal' and a:
                cutoff=round(w*(.5+.5*math.cos(ph))); layer=Image.new('RGBA',size); layer.paste(base.crop((0,0,cutoff,h)),(0,0))
            elif kind in ('snow','rain') and a:
                layer=base.copy(); draw=ImageDraw.Draw(layer); rng=np.random.default_rng(128+index); n=min(300,max(8,round(a*38)))
                font=ImageFont.load_default();
                for i in range(n):
                    xx,yy=rng.random(2); speed=int(rng.integers(1,4)); px=(xx+.018*math.sin(ph+yy*7))%1*w; py=(yy+ph/(2*math.pi)*speed)%1*h
                    color=(235,246,255,190) if kind=='snow' else (60,245,120,190); draw.text((int(px),int(py)),('*' if i%7==0 else '.') if kind=='snow' else chr(48+i%10),font=font,fill=color)
            if l.opacity<1:
                layer=layer.copy(); layer.putalpha(layer.getchannel('A').point(lambda v:round(v*l.opacity)))
            frame.alpha_composite(layer)
        rgb=frame.convert('RGB')
        if p.glow:

            small=rgb.resize((max(1,w//4),max(1,h//4)),Image.Resampling.BILINEAR)
            small=small.point(lambda v: max(0,round((v-100)*1.35)))
            small=small.filter(ImageFilter.GaussianBlur(2)).resize(size,Image.Resampling.BILINEAR)
            rgb=ImageChops.add(rgb,small.point(lambda v:round(v*p.glow*.65)))
        return rgb
