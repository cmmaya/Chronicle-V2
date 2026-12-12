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
    ui.rect(x,73,w,44,'#F5F3EF');ui.line(x,116,x+w,116)
    widths={'Chat':148,'Notes':134,'Transcript':162}
    for label in labels:
        tw=widths[label];on=label==active
        if on:ui.rect(x,73,tw,44,'#FFFFFF');ui.line(x,73,x+tw,73,'#CFA88D')
        ui.line(x+tw,78,x+tw,110,'#E5E1DA')
        grip(x+14,91)
        ui.icon(x+32,87,'chat' if label=='Chat' else 'panel',size=16)
        ui.text(x+57,87,label,13,'#292825' if on else '#777168',500 if on else 400)
        x+=tw


QUESTION='What did we decide about caching, and what should I implement first?'
INTRO='Use Redis for read-heavy endpoints, starting with /sessions.'
BODY='The team agreed to invalidate cached responses on writes and use a five-minute TTL as a fallback. Validate the impact on p95 latency first.'
STEPS=[('1. Add the cache to /sessions.','Keep the change narrow so the first rollout is easy to measure.'),('2. Wire up write invalidation.','Confirm the hooks with Ana before enabling the cache.'),('3. Measure, then expand.','Compare p95 latency with the baseline before adding more endpoints.')]


def chat(x,w,split):
    left=x+(28 if split else 112);cw=w-(56 if split else 224)
    ui.text(left,143,'Cache decisions',20,weight=500)
    ui.text(left,177,'Chronicle API review · Session chat',11,'#777168')
    bubblew=cw if split else 618;bx=left+cw-bubblew
    ui.rect(bx,223,bubblew,81,'#F4F1EC',14)
    paragraph(bx+20,242,bubblew-40,QUESTION,14)
    ui.rect(left,340,25,25,'#292825',7);ui.text(left+6,342,'c',17,'#FFFFFF',500)
    ui.text(left+40,343,'Chronicle',13,weight=600);ui.text(left+140,344,'From this session',11,'#777168')
    ax=left+40;aw=cw-40;y=389
    y=paragraph(ax,y,aw,INTRO,15,weight=500)+18
    y=paragraph(ax,y,aw,BODY,14)+22
    for title,body in STEPS:
        y=paragraph(ax,y,aw,title,14,weight=500)+4
        y=paragraph(ax,y,aw,body,13,'#625E57')+16
    selected.button(ax,y+2,211,'↗  Transcript · 12:48–14:10')
    selected.button(ax+222,y+2,132,'↗  Session notes')
    ui.text(ax,y+49,'Copy    ·    Retry',11,'#777168')
    # The narrower composer keeps its context on a separate compact row.
    cy=828;ui.rect(left,cy,cw,116,'#FFFFFF',14,'#C8C2B9')
    ui.text(left+18,cy+18,'Ask a follow-up…',15,'#777168')
    ui.icon(left+17,cy+78,'plus',size=18)
    ui.rect(left+48,cy+73,205,28,'#F4F1EC',6)
    ui.text(left+59,cy+80,'Chronicle API review',12)
    ui.text(left+cw-154,cy+80,'Local AI  ⌄',11,'#625E57')
    ui.rect(left+cw-48,cy+71,32,32,'#292825',16)
    ui.icon(left+cw-41,cy+78,'arrow','#FFFFFF',18)
    assert y+68<cy, (split,y)


def transcript(x,w):
    left=x+28;cw=w-56
    ui.text(left,143,'Transcript',20,weight=500)
    ui.text(left,177,'Chronicle API review · 32 min',11,'#777168')
    ui.rect(left,219,cw,36,'#F8F7F4',8,'#E6E3DF');ui.icon(left+12,229,'search',size=15)
    ui.text(left+38,229,'Find in transcript',12,'#777168')
    ui.text(left,278,'All speakers  ⌄',12,'#625E57');ui.text(left+cw-113,278,'Copy    ·    •••',12,'#625E57')
    ui.line(left,310,left+cw,310)
    rows=[('12:24','Ana','The list endpoints are doing the same database reads over and over. We should start with the sessions endpoint.'),
          ('12:48','Moncho','Let’s use Redis for the read-heavy endpoints, starting with /sessions. We can expand once we have measured the impact.'),
          ('13:16','Ana','Agreed. Invalidate on writes, and keep a five-minute TTL as a fallback. I’ll confirm where the invalidation hooks should go.'),
          ('14:10','Moncho','Before we roll it out further, compare p95 latency with our baseline. That’s our first check.'),
          ('14:36','Ana','I’ll add the proposal to the session documents. Let’s follow up before the next review.')]
    y=334
    for time,speaker,body in rows:
        focus=time in ['12:48','13:16','14:10']
        # Linked source passage from Chat highlighted without covering surrounding context.
        f=QFont('DejaVu Sans');f.setPixelSize(14)
        bh=QFontMetricsF(f).boundingRect(QRectF(0,0,cw-32,1000),Qt.TextFlag.TextWordWrap,body).height()
        height=bh+55
        if focus:
            ui.rect(left-10,y-9,cw+20,height,'#F0F6F7',8)
            ui.rect(left-10,y-9,3,height,'#BBDCE5',1)
        ui.text(left+6,y,time,11,'#625E57');ui.text(left+64,y,speaker,12,weight=500)
        paragraph(left+6,y+27,cw-12,body,14)
        y+=height+15
    ui.line(left,877,left+cw,877)
    ui.rect(left,901,30,30,'#292825',15);ui.text(left+10,906,'▶',12,'#FFFFFF')
    ui.text(left+43,910,'12:48 / 32:00',11,'#625E57')
    ui.rect(left+160,915,cw-221,3,'#E6E3DF',1);ui.rect(left+160,915,90,3,'#8A8071',1)
    ui.text(left+cw-33,909,'1×',12,'#625E57')


def render(split):
    im=selected.shell('chat','Chat / Chronicle API review')
    if split:
        tabs(252,594,['Chat','Notes'],'Chat');tabs(846,594,['Transcript'],'Transcript')
        chat(252,594,True);transcript(846,594)
        ui.rect(844,117,4,843,'#E9E5DE')
        ui.rect(845,493,2,29,'#A69C8F',1)
    else:
        tabs(252,1188,['Chat','Notes','Transcript'],'Chat');chat(252,1188,False)
        ui.icon(1398,87,'panel',size=17)
    selected.save(im,'chat-tabs-split.png' if split else 'chat-tabs-single.png')

if __name__=='__main__':
    render(False);render(True)
