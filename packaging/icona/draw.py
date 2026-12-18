import cairocffi as cairo, math
PAL=[(123,166,142),(242,233,216),(140,106,66),(217,165,119),(217,138,126)]
def rgb(c,a=1): return (c[0]/255,c[1]/255,c[2]/255,a)
def squircle(ctx,x,y,s,r=None):
    # superel·lipse (forma de les icones de macOS)
    import math as m
    n=5.0; a=s/2; cx,cy=x+a,y+a; ctx.new_path()
    for i in range(361):
        t=m.radians(i); c,sn=m.cos(t),m.sin(t)
        px=cx+a*(abs(c)**(2/n))*(1 if c>=0 else -1); py=cy+a*(abs(sn)**(2/n))*(1 if sn>=0 else -1)
        ctx.line_to(px,py) if i else ctx.move_to(px,py)
    ctx.close_path()
def fib(n,i):
    y=1-(i+.5)/n*2; r=math.sqrt(1-y*y); th=i*2.399963229728653
    return math.cos(th)*r,y,math.sin(th)*r
def lerp(a,b,t): return tuple(a[i]+(b[i]-a[i])*t for i in range(3))

def bg_dark(ctx,S,pad):
    squircle(ctx,pad,pad,S-2*pad)
    g=cairo.LinearGradient(0,pad,0,S-pad); g.add_color_stop_rgb(0,.17,.17,.19); g.add_color_stop_rgb(1,.07,.07,.08)
    ctx.set_source(g); ctx.fill_preserve()
    ctx.set_source_rgba(1,1,1,.10); ctx.set_line_width(S*0.004); ctx.stroke()

def sphere(ctx,cx,cy,R,n,dot,tilt=.45,rot=.6,mono=None,alpha=1.0):
    pts=[]
    for i in range(n):
        x,y,z=fib(n,i)
        x1=x*math.cos(rot)+z*math.sin(rot); z1=-x*math.sin(rot)+z*math.cos(rot)
        y1=y*math.cos(tilt)-z1*math.sin(tilt); z2=y*math.sin(tilt)+z1*math.cos(tilt)
        pts.append((z2,x1,y1,y))
    pts.sort()
    for z,x,y,lat in pts:
        depth=(1-z)/2
        k=2.6/(2.6+z)
        t=(lat+1)/2
        col = mono or (lerp(PAL[0],PAL[3],t*1.4) if t<.7 else lerp(PAL[3],PAL[4],(t-.7)/.3))
        a=(.12+.88*depth**1.6)*alpha
        ctx.set_source_rgba(*rgb(col,a))
        ctx.arc(cx+x*R*k, cy+y*R*k, dot*k*(.55+.6*depth), 0, 2*math.pi); ctx.fill()

def icon_A(S):   # esfera de partícules sobre fons fosc
    surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); ctx=cairo.Context(surf)
    pad=S*0.09; bg_dark(ctx,S,pad)
    # halo suau
    g=cairo.RadialGradient(S/2,S*.47,0,S/2,S*.47,S*.4); g.add_color_stop_rgba(0,.85,.65,.47,.18); g.add_color_stop_rgba(1,.85,.65,.47,0)
    ctx.set_source(g); ctx.paint()
    sphere(ctx,S/2,S*.5,S*.27,520,S*.0105)
    return surf

def icon_B(S):   # anell de punts amb un tram "omplint-se" (còpia en marxa) sobre crema
    surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); ctx=cairo.Context(surf)
    pad=S*0.09; squircle(ctx,pad,pad,S-2*pad)
    g=cairo.LinearGradient(0,pad,S,S-pad); g.add_color_stop_rgb(0,*[c/255 for c in (247,241,229)]); g.add_color_stop_rgb(1,*[c/255 for c in (233,222,201)])
    ctx.set_source(g); ctx.fill()
    cx,cy=S/2,S/2; rings=[(S*.27,48,S*.017),(S*.205,36,S*.015),(S*.14,24,S*.013)]
    for ri,(R,n,d) in enumerate(rings):
        for i in range(n):
            a=-math.pi/2+i/n*2*math.pi; t=i/n
            on = t < (.78,.62,.9)[ri]
            col = lerp(PAL[0],PAL[4],t) if on else (140,106,66)
            ctx.set_source_rgba(*rgb(col, 1 if on else .22))
            ctx.arc(cx+math.cos(a)*R, cy+math.sin(a)*R, d*(1.15 if on else .8),0,2*math.pi); ctx.fill()
    return surf

def icon_C(S):   # dues "targetes" (original + còpia) fetes de punts, amb gradient salvia → corall
    surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); ctx=cairo.Context(surf)
    pad=S*0.09; squircle(ctx,pad,pad,S-2*pad)
    g=cairo.LinearGradient(pad,pad,S-pad,S-pad); g.add_color_stop_rgb(0,*[c/255 for c in PAL[0]]); g.add_color_stop_rgb(1,*[c/255 for c in (96,138,116)])
    ctx.set_source(g); ctx.fill()
    def card(x,y,w,h,a,fill=None):
        r=w*.14; ctx.new_path()
        ctx.move_to(x+w*.32,y); ctx.line_to(x+w-r,y); ctx.arc(x+w-r,y+r,r,-math.pi/2,0)
        ctx.line_to(x+w,y+h-r); ctx.arc(x+w-r,y+h-r,r,0,math.pi/2); ctx.line_to(x+r,y+h); ctx.arc(x+r,y+h-r,r,math.pi/2,math.pi)
        ctx.line_to(x,y+w*.32); ctx.close_path()
        if fill: ctx.set_source_rgba(*fill); ctx.fill_preserve()
        ctx.set_source_rgba(1,1,1,a); ctx.set_line_width(S*.028); ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.stroke()
    w,h=S*.34,S*.44
    card(S*.25,S*.2,w,h,.45)
    card(S*.41,S*.34,w,h,1,fill=rgb(PAL[1],1))
    # punts dins la targeta del davant (partícules)
    import random; random.seed(3)
    for i in range(7):
        for j in range(5):
            x=S*.41+w*(.22+i*.095*1.0); y=S*.34+h*(.36+j*.12)
            if x> S*.41+w*.85: continue
            t=(i+j)/10
            ctx.set_source_rgba(*rgb(lerp(PAL[3],PAL[4],t),.95)); ctx.arc(x,y,S*.0125,0,2*math.pi); ctx.fill()
    return surf

def save(surf,path): surf.write_to_png(path)
for name,f in (("A",icon_A),("B",icon_B),("C",icon_C)):
    save(f(1024), f"icon_{name}.png")
