from __future__ import annotations
import numpy as np
from PIL import Image, ImageOps
from .model import Grid, Layer, MAX_FRAMES

RAMP = ' .,:;irsXA253hMHGS#9B&@'

def _fit_rgba(image, width, height, fit):
    image = ImageOps.exif_transpose(image).convert('RGBA')
    if not fit:
        return image.resize((width, height), Image.Resampling.LANCZOS)
    image = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA', (width, height))
    canvas.paste(image, ((width-image.width)//2, (height-image.height)//2))
    return canvas


def _detailed(image, grid, ramp, contrast, brightness, invert, fit, cell_w, cell_h, font):
    from .render import glyph_atlas
    rows, cols = grid.chars.shape

    w, h = 8, max(5, min(16, round(8 * cell_h / cell_w)))
    pixels = np.asarray(_fit_rgba(image, cols*w, rows*h, fit))
    codes = np.array(list(dict.fromkeys(ord(c) for c in ramp)), dtype=np.uint8)
    masks = glyph_atlas(font, w, h)[codes-32].reshape(len(codes), -1).astype(np.float32)/255
    coverage = masks.mean(1)
    centered = masks - coverage[:, None]
    energy = np.sum(centered**2, axis=1)
    norm = centered / np.sqrt(np.maximum(energy[:, None], 1e-6))
    lum_weights = np.array([.2126, .7152, .0722], dtype=np.float32)
    for first in range(0, rows, 8):
        last = min(rows, first+8)
        blocks = pixels[first*h:last*h].reshape(last-first,h,cols,w,4).transpose(0,2,1,3,4).reshape(-1,h*w,4)
        a = blocks[:,:,3].astype(np.float32)/255
        rgb = np.clip((blocks[:,:,:3].astype(np.float32)-127.5)*contrast+127.5+255*brightness,0,255)

        mean = (rgb*a[...,None]).sum(1)/np.maximum(a.sum(1,keepdims=True),1e-6)
        rgb = rgb*a[...,None]+mean[:,None,:]*(1-a[...,None])
        lum = rgb @ lum_weights / 255
        local = lum-lum.mean(1,keepdims=True)

        corr = np.einsum('np,kp->nk',local,norm,optimize=False)
        level = mean @ lum_weights / 255
        target = .09+.24*(1-level if invert else level)
        score = np.abs(corr) - .9*np.abs(coverage[None,:]-target[:,None])
        score[:, coverage==0] -= np.where(level[:,None]>.045, .35, 0)
        index = score.argmax(1)
        if 32 in codes:
            index[(level<.025)&(np.max(np.abs(local),axis=1)<.06)] = np.flatnonzero(codes==32)[0]
        mask = masks[index]
        weight = mask.mean(1)
        mc = mask-weight[:,None]
        delta = np.einsum('np,npc->nc',mc,rgb,optimize=False)/(energy[index,None]+.45)


        flat = np.abs(delta @ lum_weights)<30
        lift = np.minimum(85, 25+mean*.27)
        sign = np.where((level>.76) ^ invert,-1.,1.)
        delta[flat] = (lift*sign[:,None])[flat]
        bg = np.clip(mean-weight[:,None]*delta,0,255)
        fg = np.clip(mean+(1-weight[:,None])*delta,0,255)
        shape = (last-first,cols)
        grid.chars[first:last] = codes[index].reshape(shape)
        grid.bg[first:last] = bg.astype(np.uint8).reshape(*shape,3)
        grid.fg[first:last] = fg.astype(np.uint8).reshape(*shape,3)
        grid.alpha[first:last] = np.rint(a.mean(1)*255).astype(np.uint8).reshape(shape)
    return grid


def convert(image: Image.Image, cols: int, rows: int, ramp: str=RAMP, mode='color', contrast=1., brightness=0., invert=False, fit=True, background=(0,0,0), cell_w=8, cell_h=12, font='DejaVuSansMono.ttf') -> Grid:
    if not ramp or any(not 32<=ord(c)<=126 for c in ramp):
        raise ValueError('Use printable ASCII characters')
    if mode not in ('detail','color','mono','green'):
        raise ValueError('Unknown conversion mode')
    g=Grid.blank(cols,rows)
    if mode=='detail':
        return _detailed(image,g,ramp,contrast,brightness,invert,fit,cell_w,cell_h,font)
    image=_fit_rgba(image,cols*cell_w,rows*cell_h,True) if fit else ImageOps.exif_transpose(image).convert("RGBA")
    a=np.asarray(image.resize((cols,rows),Image.Resampling.BOX),dtype=np.uint8)
    rgb=a[:,:,:3].astype(np.float32)
    rgb=np.clip((rgb-127.5)*contrast+127.5+brightness*255,0,255)
    lum=rgb@np.array([.2126,.7152,.0722],np.float32)/255
    idx=np.rint((1-lum if invert else lum)*(len(ramp)-1)).astype(np.int32)
    g.chars[:]=np.frombuffer(ramp.encode('ascii'),np.uint8)[idx]
    if mode=='mono': g.fg[:]=255
    elif mode=='green': g.fg[:]=(95,255,140)
    else: g.fg[:]=rgb.astype(np.uint8)
    g.bg[:]=background; g.alpha[:]=a[:,:,3]
    return g


def image_dimensions(image, cols, cell_w=8, cell_h=12, max_rows=250):
    w,h = ImageOps.exif_transpose(image).size
    return cols, max(8,min(max_rows,100_000//cols,round(cols*cell_w*h/(cell_h*w))))


def reference_ascii(image: Image.Image, cols: int, rows: int, *, contrast=1., brightness=0., fit=False, cell_w=8, cell_h=12) -> Grid:
    g=Grid.blank(cols,rows)
    w,h=8,max(5,min(16,round(8*cell_h/cell_w)))
    raw=np.asarray(_fit_rgba(image,cols*w,rows*h,fit)).reshape(rows,h,cols,w,4).transpose(0,2,1,3,4).reshape(rows,cols,h*w,4)
    a=np.clip((raw[:,:,:,:3].astype(np.float32)-127.5)*contrast+127.5+255*brightness,0,255).astype(np.uint8)
    lum=a.astype(np.float32)@np.array([.2126,.7152,.0722],np.float32)
    order=np.argsort(lum,axis=2)
    dark=np.take_along_axis(a,order[:,:,:24,None],axis=2).mean(axis=2)
    light=np.take_along_axis(a,order[:,:,-16:,None],axis=2).mean(axis=2)
    g.bg[:]=dark.astype(np.uint8); g.fg[:]=light.astype(np.uint8)
    spread=lum.max(2)-lum.min(2)
    palette=np.frombuffer(b'.:+*08@#$',np.uint8)
    rng=np.random.default_rng(42)
    g.chars[:]=np.where(spread<18,32,np.where(spread<65,46,palette[rng.integers(2,len(palette),(rows,cols))]))
    g.alpha[:]=np.rint(raw[:,:,:,3].mean(2)).astype(np.uint8)
    return g

def import_video(path, cols, rows, sample_fps=12, max_frames=MAX_FRAMES, **kwargs):
    import cv2
    sample_fps=min(30,max(1,float(sample_fps)))
    cap=cv2.VideoCapture(str(path))
    if not cap.isOpened(): raise ValueError('Cannot open video')
    frames=[]
    try:
        fps=cap.get(cv2.CAP_PROP_FPS) or sample_fps
        if not np.isfinite(fps) or fps<=0: fps=sample_fps
        actual=min(fps,sample_fps); next_at=0.; i=0
        limit=min(max_frames,MAX_FRAMES,max(1,96*1024*1024//(cols*rows*8)))
        while len(frames)<limit:
            ok,frame=cap.read()
            if not ok: break
            if i/fps+1e-8>=next_at:
                frames.append(convert(Image.fromarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)),cols,rows,**kwargs)); next_at+=1/actual
            i+=1
    finally: cap.release()
    if not frames: raise ValueError('No video frames')
    return Layer('Video',frames[0].copy(),frames=frames,source_fps=actual)

def import_gif(path, cols, rows, sample_fps=12, **kwargs):
    from PIL import ImageSequence
    sample_fps=min(30,max(1,float(sample_fps)))
    frames=[]; elapsed=0.; next_at=0.
    limit=min(MAX_FRAMES,max(1,96*1024*1024//(cols*rows*8)))
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            elapsed+=max(10,frame.info.get('duration',100))/1000
            if next_at<elapsed and len(frames)<limit:
                grid=convert(frame.copy(),cols,rows,**kwargs)
                while next_at<elapsed and len(frames)<limit:
                    frames.append(grid); next_at+=1/sample_fps
            if len(frames)>=limit: break
    if not frames: raise ValueError('No GIF frames')
    return Layer('GIF',frames[0].copy(),frames=frames,source_fps=sample_fps)
