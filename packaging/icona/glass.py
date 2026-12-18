import cairocffi as cairo, math, io
from PIL import Image
from draw import squircle
H=lambda h: tuple(int(h[i:i+2],16)/255 for i in (1,3,5))

def base(ctx,S,top,bot,dark=False,grid=False):
    pad=S*.085; s=S-2*pad
    # ombra exterior suau
    for i in range(10):
        squircle(ctx,pad,pad+S*.012,s); ctx.set_source_rgba(0,0,0,.018); ctx.set_line_width(S*.004*(i+1)); ctx.stroke()
    squircle(ctx,pad,pad,s)
    g=cairo.LinearGradient(0,pad,0,pad+s); g.add_color_stop_rgb(0,*H(top)); g.add_color_stop_rgb(1,*H(bot))
    ctx.set_source(g); ctx.fill_preserve(); ctx.save(); ctx.clip()
    if grid:
        ctx.set_source_rgba(1,1,1,.045); ctx.set_line_width(S*.0025)
        n=12
        for i in range(1,n):
            x=pad+s*i/n; ctx.move_to(x,pad); ctx.line_to(x,pad+s); ctx.move_to(pad,x); ctx.line_to(pad+s,x)
        ctx.stroke()
    # brillantor de vidre a dalt
    g=cairo.LinearGradient(0,pad,0,pad+s*.55); g.add_color_stop_rgba(0,1,1,1,.30 if not dark else .10); g.add_color_stop_rgba(1,1,1,1,0)
    ctx.set_source(g); ctx.paint()
    # resplendor a baix
    g=cairo.RadialGradient(S/2,pad+s*1.05,0,S/2,pad+s*1.05,s*.7); g.add_color_stop_rgba(0,1,1,1,.12 if not dark else .05); g.add_color_stop_rgba(1,1,1,1,0)
    ctx.set_source(g); ctx.paint()
    ctx.restore()
    # vora de vidre
    squircle(ctx,pad+S*.003,pad+S*.003,s-S*.006)
    g=cairo.LinearGradient(0,pad,0,pad+s); g.add_color_stop_rgba(0,1,1,1,.55 if not dark else .28); g.add_color_stop_rgba(.5,1,1,1,.08); g.add_color_stop_rgba(1,1,1,1,.25 if not dark else .12)
    ctx.set_source(g); ctx.set_line_width(S*.006); ctx.stroke()
    return pad,s

def card_path(ctx,x,y,w,h,r,notch):
    ctx.new_path(); ctx.move_to(x+notch,y); ctx.line_to(x+w-r,y); ctx.arc(x+w-r,y+r,r,-math.pi/2,0)
    ctx.line_to(x+w,y+h-r); ctx.arc(x+w-r,y+h-r,r,0,math.pi/2); ctx.line_to(x+r,y+h); ctx.arc(x+r,y+h-r,r,math.pi/2,math.pi)
    ctx.line_to(x,y+notch); ctx.close_path()

def glyph_shadow(ctx,S,fn,alpha=.22):
    ctx.save(); ctx.translate(0,S*.012)
    for k in range(6):
        fn(ctx, (0,0,0,alpha/6), S*.004*k)
    ctx.restore()

# ---------------------------------------------------------------- A: targeta amb check (blanc sobre corall)
def A(S, mono=None):
    surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); ctx=cairo.Context(surf)
    if not mono: base(ctx,S,"#E9A08F","#C9705F")
    w,h=S*.40,S*.50; x,y=(S-w)/2,(S-h)/2+S*.01
    def draw(c, col, grow=0):
        card_path(c,x-grow,y-grow,w+2*grow,h+2*grow,S*.06,S*.13); c.set_source_rgba(*col); c.fill()
    if not mono: glyph_shadow(ctx,S,draw)
    ctx.push_group()
    draw(ctx,(1,1,1,1) if not mono else mono)
    # contactes de la targeta + check, retallats
    ctx.set_operator(cairo.OPERATOR_CLEAR)
    for i in range(3):
        cx=x+w*(.42+i*.17); ctx.rectangle(cx-S*.012,y+S*.045,S*.024,S*.07); ctx.fill()
    ctx.set_line_width(S*.055); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.move_to(x+w*.26,y+h*.62); ctx.line_to(x+w*.45,y+h*.79); ctx.line_to(x+w*.77,y+h*.43); ctx.stroke()
    ctx.pop_group_to_source(); ctx.paint()
    return surf

# ---------------------------------------------------------------- B: fletxes de sincronització amb degradat (fons grafit amb graella)
GRAD=['#3DDC97','#FFC247','#FF5E7E']
def B(S, mono=None):
    surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); ctx=cairo.Context(surf)
    if not mono: base(ctx,S,"#2A2A30","#121215",dark=True,grid=True)
    cx,cy,R=S/2,S/2,S*.215; lw=S*.075
    def arrow(a0,a1):
        ctx.new_path(); ctx.arc(cx,cy,R,a0,a1); ctx.set_line_width(lw); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.stroke()
        # punta: triangle centrat sobre l'arc, apuntant en la direcció del gir
        bx,by=cx+math.cos(a1)*R,cy+math.sin(a1)*R
        tx,ty=-math.sin(a1),math.cos(a1)          # tangent (sentit horari)
        nx,ny=math.cos(a1),math.sin(a1)           # radial
        L=lw*1.25; Wd=lw*1.2
        ctx.new_path()
        ctx.move_to(bx+tx*L,by+ty*L)
        ctx.line_to(bx+nx*Wd-tx*lw*.15,by+ny*Wd-ty*lw*.15)
        ctx.line_to(bx-nx*Wd-tx*lw*.15,by-ny*Wd-ty*lw*.15)
        ctx.close_path(); ctx.set_line_join(cairo.LINE_JOIN_ROUND); ctx.set_line_width(lw*.25)
        ctx.fill_preserve(); ctx.stroke()
    if mono:
        ctx.set_source_rgba(*mono)
    else:
        g=cairo.LinearGradient(cx-R,cy-R,cx+R,cy+R)
        for k,c in enumerate(GRAD): g.add_color_stop_rgb(k/(len(GRAD)-1),*H(c))
        ctx.set_source(g)
    arrow(math.radians(195),math.radians(318))
    arrow(math.radians(15),math.radians(138))
    if not mono:
        # brillantor central suau
        gg=cairo.RadialGradient(cx,cy,0,cx,cy,R*1.6); c=H(GRAD[len(GRAD)//2]); gg.add_color_stop_rgba(0,*c,.22); gg.add_color_stop_rgba(1,*c,0)
        ctx.set_source(gg); ctx.arc(cx,cy,R*1.6,0,2*math.pi); ctx.fill()
    return surf

# ---------------------------------------------------------------- C: dues capes (original + còpia), blanc sobre salvia
def C(S, mono=None):
    surf=cairo.ImageSurface(cairo.FORMAT_ARGB32,S,S); ctx=cairo.Context(surf)
    if not mono: base(ctx,S,"#9CC3AB","#5E8C74")
    s=S*.33; r=S*.075
    def rr(c,x,y,w,h,r):
        c.new_path(); c.arc(x+w-r,y+r,r,-math.pi/2,0); c.arc(x+w-r,y+h-r,r,0,math.pi/2); c.arc(x+r,y+h-r,r,math.pi/2,math.pi); c.arc(x+r,y+r,r,math.pi,1.5*math.pi); c.close_path()
    x1,y1=S*.25,S*.25; x2,y2=S*.42,S*.42
    # capa del darrere: vidre semitransparent
    rr(ctx,x1,y1,s,s,r); ctx.set_source_rgba(*(mono[:3]+(mono[3]*.45,) if mono else (1,1,1,.42))); ctx.fill()
    if not mono:
        def fr(c,col,grow): rr(c,x2-grow,y2-grow,s+2*grow,s+2*grow,r); c.set_source_rgba(*col); c.fill()
        glyph_shadow(ctx,S,fr,.3)
    rr(ctx,x2,y2,s,s,r); ctx.set_source_rgba(*(mono or (1,1,1,1))); ctx.fill()
    # check retallat a la capa del davant
    ctx.save(); ctx.set_operator(cairo.OPERATOR_CLEAR if mono else cairo.OPERATOR_OVER)
    if not mono: ctx.set_source_rgb(*H("#6F9E85"))
    ctx.set_line_width(S*.045); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    ctx.move_to(x2+s*.27,y2+s*.52); ctx.line_to(x2+s*.44,y2+s*.69); ctx.line_to(x2+s*.74,y2+s*.35); ctx.stroke(); ctx.restore()
    return surf

def pil(surf): return Image.open(io.BytesIO(surf.write_to_png())).convert("RGBA")
