"""BU239 semantic palette, contrast evidence and source-level Dark rendering.
No raster conversion or application imports. Existing approved Light assets are untouched.
"""
import json
import re
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOKENS = {
    'light': {'canvas':'#FFFFFF','navigation':'#F4F1EC','surface':'#F6F5F2',
              'hover':'#EAE6DF','pressed':'#E3DED5','text':'#292825',
              'secondary':'#514C45','muted':'#514C45','border':'#C8C2B9',
              'control_border':'#777168','focus':'#376879','action':'#292825',
              'on_action':'#FFFFFF','blue':'#BBDCE5','olive':'#ECEEDF',
              'beige':'#D9C4B0','accent':'#CFA88D','error':'#8E4D3D',
              'success':'#37644D','disabled_text':'#514C45'},
    'dark': {'canvas':'#202220','navigation':'#272824','surface':'#2D302C',
             'hover':'#383C35','pressed':'#44483E','text':'#F2F0E9',
             'secondary':'#D1CEC4','muted':'#D1CEC4','border':'#5C6156',
             'control_border':'#999F91','focus':'#91C5D5','action':'#E4DED2',
             'on_action':'#202220','blue':'#344D55','olive':'#414634',
             'beige':'#514438','accent':'#CFA88D','error':'#F0B29D',
             'success':'#A9CBB6','disabled_text':'#D1CEC4'}
}

def luminance(h):
    c=[int(h[i:i+2],16)/255 for i in (1,3,5)]
    c=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in c]
    return sum(v*w for v,w in zip(c,(.2126,.7152,.0722)))

def ratio(a,b):
    a,b=sorted((luminance(a),luminance(b)))
    return (b+.05)/(a+.05)

def evidence():
    rows=['# BU239 contrast evidence','',
          'Computed from opaque sRGB tokens with WCAG relative luminance; normal text ≥4.5:1, meaningful control boundaries/focus ≥3:1. Decorative dividers are exempt. Ratios below are unrounded for assertions; display rounded to two places. Static evidence, not an audit of future widgets.','',
          '| Theme | Foreground / background | Ratio | Threshold |',
          '|---|---|---:|---:|']
    for theme,t in TOKENS.items():
        pairs=[(fg,bg,4.5) for fg in ('text','secondary','muted','disabled_text')
               for bg in ('canvas','navigation','surface','hover','pressed','blue','olive','beige')]
        pairs += [('on_action','action',4.5),('error','canvas',4.5),('success','canvas',4.5)]
        pairs += [(fg,bg,3) for fg in ('focus','control_border') for bg in ('canvas','navigation','surface')]
        for fg,bg,minimum in pairs:
            value=ratio(t[fg],t[bg])
            assert value >= minimum, (theme, fg, bg, value)
            rows.append(f'| {theme} | {fg} / {bg} | {value:.2f} | {minimum} |')
    (ROOT/'contrast.md').write_text('\n'.join(rows)+'\n')
    (ROOT/'tokens.json').write_text(json.dumps(TOKENS,indent=2)+'\n')

# Source literal mapping is explicit so historical preview colour roles remain reviewable.
# Dark is drawn afresh by the same Qt paths/fonts/geometry, not recoloured PNGs.
def dark_colour(h):
    h=h.upper();t=TOKENS['dark']
    specific={'#FFFFFF':'canvas','#292825':'text','#49443B':'text','#49473F':'text',
              '#585A45':'text','#5E5B55':'secondary','#625E57':'secondary',
              '#706A62':'muted','#777168':'muted','#928B80':'muted','#A69C8F':'control_border',
              '#638071':'success','#733F34':'error','#8E4D3D':'error',
              '#BBDCE5':'blue','#ECEEDF':'olive','#D9C4B0':'beige','#CFA88D':'accent',
              '#E8E3DB':'hover','#F4F1EC':'navigation','#E3DED5':'pressed','#EAE6DF':'hover','#C8C2B9':'control_border'}
    if h in specific:return t[specific[h]]
    return t['border'] if luminance(h)<.78 else t['surface']

def load(name,path):
    module=types.ModuleType(name);module.__file__=str(path);sys.modules[name]=module
    source=re.sub(r'#[0-9A-Fa-f]{6}',lambda m:dark_colour(m[0]),path.read_text())
    exec(compile(source,str(path),'exec'),module.__dict__)
    return module

def render():
    ui=load('render_previews',ROOT/'render_previews.py')
    selected=load('render_selected',ROOT/'render_selected.py')
    tabs=load('render_tabs',ROOT/'render_tabs.py')
    # Action foreground/background are inverse roles, unlike ordinary text/canvas.
    original_icon=ui.icon
    def icon(x,y,kind,color=TOKENS['dark']['secondary'],size=18):
        if kind=='arrow' and color==TOKENS['dark']['canvas']:
            color=TOKENS['dark']['on_action']
        original_icon(x,y,kind,color,size)
    ui.icon=icon
    original_rect=ui.rect
    def rect(x,y,w,h,fill,rad=0,border=None):
        if fill==TOKENS['dark']['text']:fill=TOKENS['dark']['action']
        original_rect(x,y,w,h,fill,rad,border)
    ui.rect=rect
    original_save=selected.save
    selected.save=lambda im,name:original_save(im,name.replace('.png','-dark.png'))
    selected.home();tabs.render(False);tabs.render(True)
    companion=load('render_companion',ROOT/'companion/render_companion.py')
    for name,fn in [('notes',companion.notes),('transcript',companion.transcript),('chat',companion.chat)]:
        im=fn();ui.p.end();assert im.save(str(ROOT/'companion'/f'companion-{name}-dark.png'))

if __name__=='__main__':
    evidence();render()
