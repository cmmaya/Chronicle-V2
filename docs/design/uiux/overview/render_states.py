"""BU240 static fixture states. No Chronicle application/runtime imports."""
import json
from pathlib import Path
import render_refined as r
ui, o, tabs = r.ui, r.o, r.tabs
TOKENS=json.loads((Path(__file__).parent.parent/'theme/tokens.json').read_text())['light']
OUT=Path(__file__).parent

def label(x,y,text,size=13,role='text',weight=400):
    r.styled(x,y,text,size,TOKENS[role],weight)

def panel(x,y,w,h,title):
    r.soft_panel(x,y,w,h,title,False)

def prepared():
    im=o.shell()
    ui.rect(16,280,220,80,TOKENS['navigation'])
    label(24,296,'No conversations yet',12,'secondary')
    ui.rect(280,100,1130,840,TOKENS['canvas'])
    label(288,108,'Chronicle API review',26,weight=600)
    label(1160,111,'Prepared · not recorded',12,'secondary')
    label(288,154,'Review cache invalidation, API latency and the next implementation steps.',13,'secondary')
    ui.rect(1323,147,81,32,TOKENS['surface'],4,TOKENS['control_border']);label(1342,155,'Edit',12)
    ui.line(288,198,1404,198)
    panel(288,222,744,192,'Summary')
    label(304,282,'No summary yet',15,weight=600)
    label(304,315,'Record this event to create a transcript and summary.',13,'secondary')
    panel(288,426,366,232,'Notes')
    label(304,486,'Preparation notes',14,weight=600)
    tabs.paragraph(304,520,330,'Ask Ana about invalidation hooks. Compare the baseline latency before choosing the rollout scope.',13)
    label(304,618,'Open notes →',12,'secondary')
    panel(666,426,366,232,'Transcript')
    label(682,486,'No transcript yet',14,weight=600)
    tabs.paragraph(682,520,330,'The transcript appears after recording starts. No audio has been captured.',13)
    panel(1044,222,360,143,'Properties')
    for i,(k,v) in enumerate([('Event','Mon, Dec 14 · 13:30'),('Length','30 min scheduled'),('Folder','Project / Chronicle'),('Guests','Moncho, Ana')]):
        label(1060,278+i*20,k,11,'secondary');label(1134,278+i*20,v,11)
    panel(1044,377,360,116,'Documents')
    label(1060,435,'api-cache-proposal.pdf',12);label(1060,461,'endpoint-latency.csv',12)
    panel(1044,505,360,274,'Previous conversations')
    label(1060,566,'No conversations yet',14,weight=600)
    tabs.paragraph(1060,601,315,'Ask about the attached proposal to prepare for this event.',13)
    o.composer()
    return im

CONTENT={
 'summary':('Summary','Decision: Redis for read-heavy endpoints, starting with /sessions.\n\nCache policy: Invalidate on writes; keep a five-minute fallback TTL.\n\nNext step: Measure p95 latency before expanding the rollout.'),
 'notes':('Notes','Implementation notes\n\nStart with /sessions. Confirm ownership of invalidation hooks.\n\nFollow up with Ana before the next review.'),
 'transcript':('Transcript','12:48 · Moncho\nLet’s use Redis for the read-heavy endpoints.\n\n13:16 · Ana\nInvalidate on writes, with a five-minute TTL.'),
 'documents':('Documents','api-cache-proposal.pdf\nLocal document · 4 pages\n\nendpoint-latency.csv\nLocal document · 18 rows\n\nChoose a document to read. Files stay attached to this session.')}

def focused(key):
    title,body=CONTENT[key]
    im=o.shell();ui.rect(280,73,1130,868,TOKENS['canvas'])
    ui.rect(288,80,184,36,TOKENS['surface'],4,TOKENS['control_border'])
    label(300,89,'‹ Back to overview',13,weight=500)
    label(288,139,'Chronicle API review',21,weight=600)
    label(288,180,title,16,weight=600)
    ui.line(288,219,1404,219)
    y=253
    for line in body.split('\n'):
        y=tabs.paragraph(312,y,990,line,15)+16 if line else y+12
    label(312,890,'Local session content · reading view',12,'secondary')
    return im

def save(im,name):
    ui.p.end();assert im.save(str(OUT/name));print(OUT/name)

if __name__=='__main__':
    save(prepared(),'overview-a-prepared.png')
    for key in CONTENT:save(focused(key),f'focused-{key}.png')
    save(r.overview(),'overview-a-back-restored.png')
    # Same fixture and renderer: proves static Back destination, not a runtime navigation test.
    from PySide6.QtGui import QImage
    expected=QImage(str(OUT/'overview-a-refined.png'))
    restored=QImage(str(OUT/'overview-a-back-restored.png'))
    assert not expected.isNull() and expected==restored
    for path in OUT.glob('*.png'):
        im=QImage(str(path));assert (im.width(),im.height())==(1440,960),path
    print('PASS: image dimensions; Back destination equals approved completed fixture')
