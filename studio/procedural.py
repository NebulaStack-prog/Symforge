import numpy as np
from .model import Grid, Layer, Effect, Project

PRESETS=('Black hole','Ocean wave','Flame','Matrix rain','Starfield','Christmas tree','Rose')

def palette(v, stops):
    v=np.clip(v,0,1); x=v*(len(stops)-1); i=np.minimum(x.astype(int),len(stops)-2); f=(x-i)[...,None]
    stops=np.asarray(stops); return (stops[i]*(1-f)+stops[i+1]*f).astype(np.uint8)

def generate(name, cols, rows, seed=42):
    g=Grid.blank(cols,rows); rng=np.random.default_rng(seed)
    y,x=np.mgrid[0:rows,0:cols].astype(np.float32); x=(x+.5)/cols*2-1; y=(y+.5)/rows*2-1
    noise=rng.random(x.shape); stars=(noise>.987)*(.35+noise*.65)
    effect=Effect('twinkle',.35)
    bg=(0,0,0)
    if name=='Black hole':
        yy=y+.24*x; r=np.hypot(x,yy*3.1); disk=np.exp(-((r-.58)/.11)**2)*(.62+.38*np.sin(52*r+10*x)**2)
        arc=np.exp(-((np.hypot(x,y*1.25)-.30)/.025)**2)*(.55+.45*np.cos(5*x))
        v=np.maximum(stars*.55,np.maximum(disk,arc)); colors=[(10,4,0),(95,19,3),(230,68,6),(255,174,55),(255,248,200)]
    elif name=='Ocean wave':
        crest=.18*np.sin(4*x)+.12*np.cos(7*x); v=np.maximum(np.exp(-((y-crest)/.095)**2),.65*np.exp(-((y-crest-.24)/.16)**2))*(.65+.35*noise); colors=[(0,8,18),(9,45,95),(20,150,210),(96,225,249),(238,255,255)]; effect=Effect('wave',1.8)
    elif name=='Flame':
        h=(1-y)/2; center=.075*np.sin(13*y); v=np.clip(1-np.abs(x-center)/(.06+.55*(1-h)**.8)-h*.85+(noise-.5)*.24,0,1); v*=np.clip((y+1)*3,0,1); colors=[(10,0,0),(120,5,0),(235,43,1),(255,150,8),(255,250,169)]; effect=Effect('wave',1.2)
    elif name=='Matrix rain':
        phase=rng.random(cols); v=np.maximum(0,1-((y+1)/2+phase)%1*3)*(.5+.5*noise); colors=[(0,5,0),(0,40,9),(0,120,28),(45,245,80),(220,255,230)]; effect=Effect('rain',2)
    elif name=='Starfield':
        v=np.maximum(stars,np.exp(-((y+.35*x+.12*np.sin(7*x))/.22)**2)*noise*.48); colors=[(2,1,10),(34,22,92),(107,57,185),(179,149,255),(255,248,234)]
    elif name=='Christmas tree':
        tree=np.zeros(x.shape,bool)
        for top,bottom,width in [(-.82,-.22,.31),(-.58,.12,.48),(-.32,.46,.66),(-.06,.75,.83)]:
            tree |= (y>=top)&(y<=bottom)&(np.abs(x)<width*(y-top)/(bottom-top))
        v=np.where(tree,.25+.75*noise,stars*.6); colors=[(0,3,0),(12,52,5),(36,105,10),(126,186,27),(236,255,140)]
        g.fg[:]=palette(v,colors)
        garland=tree&(np.abs(np.sin(18*y+5*x+3*x*x))<.17)
        g.fg[garland]=(255,190,54); v[garland]=.95
        balls=tree&(noise>.986); g.fg[balls]=(255,53,35); v[balls]=1
        star=(np.abs(x)<.025)&(np.abs(y+.85)<.12) | (np.abs(y+.85)<.028)&(np.abs(x)<.13)
        g.fg[star]=(255,239,156); v[star]=1
        for cx,w,h,color in [(-.55,.14,.18,(205,35,18)),(-.2,.15,.25,(216,156,15)),(.20,.17,.19,(195,41,20)),(.56,.13,.23,(225,171,31))]:
            box=(np.abs(x-cx)<w)&(y>.92-h)&(y<.92); ribbon=box&((np.abs(x-cx)<.025)|(np.abs(y-(.92-h+.04))<.023)); g.fg[box]=color; g.fg[ribbon]=(255,237,155); v[box]=.65; v[ribbon]=1
        colors=None
    elif name=='Rose':
        bg=(238,99,151); g.bg[:]=bg
        xx=x; yy=(y+.36)*1.25; r=np.hypot(xx,yy); theta=np.arctan2(yy,xx)
        edge=.60+.055*np.sin(5*theta+3*r)+.035*np.cos(9*theta)
        bloom=r<edge; folds=.5+.5*np.sin(36*r-3*theta+2*np.sin(5*theta)); v=np.where(bloom,.35+.65*folds,0.)
        stem=(y>.1)&(y<.94)&(np.abs(x-.05*np.sin(5*y))<.023)
        leaf=((x+.24)**2/.25**2+(y-.5+.5*(x+.24))**2/.105**2<1)|((x-.25)**2/.25**2+(y-.64-.48*(x-.25))**2/.10**2<1)
        g.fg[:]=palette(v,[(88,0,27),(155,6,40),(220,17,67),(255,92,126),(255,226,194)])
        g.bg[bloom]=palette(v[bloom],[(65,0,18),(118,0,30),(195,12,53),(220,36,80),(248,94,129)])
        g.fg[stem|leaf]=(124,15,51); g.bg[stem|leaf]=(179,36,77); v[stem|leaf]=.65
        g.fg[~(bloom|stem|leaf)]=(255,209,201); v[~(bloom|stem|leaf)]=.12; colors=None; effect=Effect('sway',1.5)
    else: raise ValueError('Unknown preset')
    if colors is not None: g.fg[:]=palette(v,colors)
    ramp=np.frombuffer(b' .:;+*o08@#$',np.uint8); g.chars[:]=ramp[np.clip(np.rint(v*(len(ramp)-1)).astype(int),0,len(ramp)-1)]
    if name=='Rose':

        back=Grid.blank(cols,rows); back.chars[:]=46; back.fg[:]=(255,205,202); back.bg[:]=bg; back.alpha[:]=255
        g.alpha[:]=np.where(bloom|stem|leaf,255,0)
        return Project(cols,rows,background=bg,glow=.12,layers=[Layer('Pink backdrop',back),Layer('Rose',g,effect=effect)])
    g.alpha[:]=np.where(v>.035,255,0)
    layers=[Layer(name,g,effect=effect)]
    if name=='Christmas tree': layers.append(Layer('Snow',Grid.blank(cols,rows),effect=Effect('snow',1.0)))
    return Project(cols,rows,glow=.35,layers=layers)
