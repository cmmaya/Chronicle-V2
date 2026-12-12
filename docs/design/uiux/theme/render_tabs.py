"""Static BU239 studies: browser-like tabs and equal Chat/Transcript panes."""
import render_previews as ui
import render_selected as selected
from PySide6.QtGui import QFont, QColor, QFontMetricsF
from PySide6.QtCore import QRectF, Qt


def paragraph(x,y,w,s,size=14,color='#292825',weight=400):
    f=QFont('DejaVu Sans');f.setPixelSize(size);f.setWeight(QFont.Weight(weight))
    ui.p.setFont(f);ui.p.setPen(QColor(color))
    flags=Qt.TextFlag.TextWordWrap|Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop
    h=QFontMetricsF(f).boundingRect(QRectF(0,0,w,2000),flags,s).height()+5
    ui.p.drawText(QRectF(x,y,w,h),flags,s)
    return y+h


def grip(x,y):
    for dx in [0,4]:
        for dy in [0,4,8]:ui.rect(x+dx,y+dy,1.7,1.7,'#928B80',.8)


def tabs(x,w,labels,active):
    ui.rect(x,85,w,38,'#F5F3EF');ui.line(x,122,x+w,122)
    widths={'Chat':148,'Notes':134,'Transcript':162}
    for label in labels:
        tw=widths[label];on=label==active
        if on:ui.rect(x,85,tw,38,'#FFFFFF');ui.line(x,85,x+tw,85,'#CFA88D')
        ui.line(x+tw,89,x+tw,117,'#E5E1DA')
        grip(x+14,100)
        ui.icon(x+32,96,'chat' if label=='Chat' else 'panel',size=16)
        ui.text(x+57,96,label,13,'#292825' if on else '#777168',500 if on else 400)
        x+=tw


QUESTION='What did we decide about caching, and what should I implement first?'
INTRO='Use Redis for read-heavy endpoints, starting with /sessions.'
BODY='The team agreed to invalidate cached responses on writes and use a five-minute TTL as a fallback. Validate the impact on p95 latency first.'
STEPS=[('1. Add the cache to /sessions.','Keep the change narrow so the first rollout is easy to measure.'),('2. Wire up write invalidation.','Confirm the hooks with Ana before enabling the cache.'),('3. Measure, then expand.','Compare p95 latency with the baseline before adding more endpoints.')]


def chat(x,w,split):
    left=x+24 if split else x+104;cw=w-48 if split else w-208
    ui.text(left,145,'Chronicle API review',21,weight=600)
    ui.text(left,179,'Cache decisions',12,'#777168')
    ui.line(left,210,left+cw,210)
    bw=cw if split else 618;bx=left+cw-bw
    ui.rect(bx,229,bw,62,'#F7F5F1',4,'#E9E5DE')
    paragraph(bx+16,244,bw-32,QUESTION,14)
    # One bounded response section rather than widely separated text islands.
    ui.rect(left,307,cw,354 if split else 338,'#FFFFFF',4,'#E6E3DD')
    ui.rect(left+16,322,22,22,'#EAE5DC',4);ui.text(left+22,324,'c',15,'#49443B',500)
    ui.text(left+49,324,'Chronicle',12,weight=600)
    ui.text(left+148,325,'From this session',11,'#777168')
    ax=left+18;aw=cw-36;y=361
    y=paragraph(ax,y,aw,INTRO,14,weight=500)+10
    y=paragraph(ax,y,aw,BODY,13)+12
    for title,body in STEPS:
        y=paragraph(ax,y,aw,title,13,weight=500)+2
        y=paragraph(ax,y,aw,body,12,'#625E57')+10
    ui.line(ax,y+1,left+cw-18,y+1)
    ui.text(ax,y+13,'↗ Transcript · 12:48–14:10     ↗ Notes',11,'#625E57')
    ui.text(ax,y+42,'Copy    ·    Retry',11,'#777168')
    assert y+61<760, (split,y)
    # Low-contrast composer surface and border; scope is an explicit context control.
    cy=878;ui.rect(left,cy,cw,74,'#FAF9F7',5,'#E4E0D9')
    ui.text(left+14,cy+11,'Ask a follow-up…',14,'#777168')
    ui.icon(left+12,cy+46,'plus',size=16)
    ui.text(left+40,cy+47,'Scope: Chronicle API review  ⌄',11,'#625E57')
    ui.text(left+cw-125,cy+47,'Local AI  ⌄',10,'#625E57')
    ui.rect(left+cw-38,cy+39,26,26,'#E6E1D8',5)
    ui.icon(left+cw-33,cy+44,'arrow','#49443B',16)


def transcript(x,w):
    left=x+24;cw=w-48
    ui.text(left,145,'Transcript',20,weight=500)
    ui.text(left,179,'Chronicle API review · 32 min',11,'#777168')
    ui.rect(left,222,cw,32,'#FAF9F7',4,'#E6E3DD')
    ui.icon(left+10,231,'search',size=14);ui.text(left+34,230,'Find in transcript',12,'#777168')
    ui.text(left,271,'All speakers  ⌄',11,'#625E57');ui.text(left+cw-99,271,'Copy    ·    •••',11,'#625E57')
    rows=[('12:24','Ana','The list endpoints are doing the same database reads over and over. We should start with the sessions endpoint.'),
          ('12:48','Moncho','Let’s use Redis for the read-heavy endpoints, starting with /sessions. We can expand once we have measured the impact.'),
          ('13:16','Ana','Agreed. Invalidate on writes, and keep a five-minute TTL as a fallback. I’ll confirm where the invalidation hooks should go.'),
          ('14:10','Moncho','Before we roll it out further, compare p95 latency with our baseline. That’s our first check.'),
          ('14:36','Ana','I’ll add the proposal to the session documents. Let’s follow up before the next review.')]
    y=306
    for time,speaker,body in rows:
        focus=time in ['12:48','13:16','14:10']
        f=QFont('DejaVu Sans');f.setPixelSize(13)
        bh=QFontMetricsF(f).boundingRect(QRectF(0,0,cw-28,1000),Qt.TextFlag.TextWordWrap,body).height()
        height=bh+48
        ui.rect(left,y,cw,height,'#F3F7F7' if focus else '#FFFFFF',3,'#DFE8E9' if focus else '#E6E3DD')
        ui.text(left+14,y+10,time,11,'#625E57');ui.text(left+71,y+10,speaker,12,weight=500)
        paragraph(left+14,y+32,cw-28,body,13)
        y+=height+8
    # No playback UI: audio reproduction is deferred to its own future BU.
    ui.text(left,902,'5 passages shown · Transcript ready',11,'#777168')


def compact_scope():
    # A 48 px toolbar, aligned to the pane's 24 px content inset. No oversized card.
    ui.rect(252,0,1188,49,'#F1F0EC')
    ui.text(288,17,'Scope',11,'#777168')
    ui.text(338,15,'Chronicle API review',13,weight=500)
    ui.text(489,16,'⌄',12,'#625E57')
    ui.rect(1270,21,6,6,'#638071',3)
    ui.text(1285,15,'Local workspace',11,'#625E57')


def render(split):
    im=selected.shell('chat','')
    compact_scope()
    ui.p.save();ui.p.translate(0,-24)
    # Separate squared panels on a quiet gutter, with tab groups inside each panel.
    ui.rect(252,73,1188,911,'#F1F0EC')
    if split:
        panes=[(264,576),(852,576)]
        for x,w in panes:ui.rect(x,84,w,888,'#FFFFFF',4,'#DDD9D2')
        tabs(265,574,['Chat','Notes'],'Chat');tabs(853,574,['Transcript'],'Transcript')
        chat(264,576,True);transcript(852,576)
        ui.rect(845,499,2,29,'#A69C8F',1)
    else:
        ui.rect(264,84,1164,888,'#FFFFFF',4,'#DDD9D2')
        tabs(265,1162,['Chat','Notes','Transcript'],'Chat');chat(264,1164,False)
        ui.icon(1395,96,'panel',size=17)
    ui.p.restore()
    selected.save(im,'chat-tabs-split.png' if split else 'chat-tabs-single.png')

if __name__=='__main__':
    render(False);render(True)
