"""Selected A refinement and embedded previous-conversations dialog, static only."""
import render_overviews as o
from PySide6.QtGui import QFont, QColor
from PySide6.QtCore import QRectF, Qt
ui=o.ui
tabs=o.tabs

CHATS=[('Cache decisions','Fri, Dec 11 · 14:06 · 6 messages','Redis, invalidation and the first endpoint to ship.'),
       ('API review · action items','Fri, Dec 11 · 14:14 · 8 messages','Owners, follow-ups and the next review.'),
       ('Latency baseline','Fri, Dec 11 · 14:22 · 4 messages','How to measure p95 before the rollout.'),
       ('Redis rollout checklist','Fri, Dec 11 · 14:31 · 5 messages','A short implementation and verification checklist.')]


def styled(x,y,value,size=13,color='#292825',weight=400,italic=False):
    f=QFont('DejaVu Sans');f.setPixelSize(size);f.setWeight(QFont.Weight(weight));f.setItalic(italic)
    ui.p.setFont(f);ui.p.setPen(QColor(color))
    ui.p.drawText(QRectF(x,y,1100,40),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop,value)


def soft_panel(x,y,w,h,title,link=True):
    ui.rect(x,y+3,w,h,'#0A000000',6)
    ui.rect(x,y+1,w,h,'#06000000',6)
    ui.rect(x,y,w,h,'#FFFFFF',5,'#DDD7CE')
    accent={'Summary':'#BBDCE5','Notes':'#ECEEDF','Transcript':'#D9C4B0',
            'Properties':'#ECEEDF','Documents':'#D9C4B0','Previous conversations':'#CFA88D'}.get(title,'#ECEEDF')
    ui.rect(x+1,y+1,w-2,43,accent,4)
    styled(x+16,y+13,title,14,weight=600)
    if link:styled(x+w-62,y+15,'Open →',11,'#494137',500)
    ui.line(x+1,y+44,x+w-1,y+44,'#DAD3C7')


def overview():
    im=o.shell();o.panel=soft_panel
    ui.rect(287,104,730,43,'#FFFFFF')
    styled(288,108,'Chronicle API review',26,weight=650)
    ui.rect(288,150,990,30,'#FFFFFF')
    styled(288,153,'Review cache invalidation, API latency and the next implementation steps.',13,'#625E57',italic=True)
    soft_panel(288,222,744,192,'Summary')
    for i,(lead,body) in enumerate([('Decision','Redis for read-heavy endpoints, starting with /sessions.'),
                                   ('Cache policy','Invalidate on writes; five-minute fallback TTL.'),
                                   ('Next step','Measure p95 latency before expanding the rollout.')]):
        yy=282+i*40
        styled(304,yy,lead,12,'#3D5962',600)
        styled(419,yy,body,13,weight=450)
        if i<2:ui.line(304,yy+29,1016,yy+29,'#EDF0EE')
    soft_panel(288,426,366,232,'Notes')
    styled(304,486,'Implementation notes',13,weight=600)
    tabs.paragraph(304,515,334,'Start with /sessions. Confirm ownership of invalidation hooks.',13)
    styled(304,574,'Follow up with Ana',12,'#625E57',500,True)
    styled(304,596,'before the next review.',12,'#625E57',italic=True)
    soft_panel(666,426,366,232,'Transcript')
    styled(682,486,'12:48  ·  Moncho',11,'#705B49',600)
    styled(682,512,'“Let’s use Redis for the',13,italic=True)
    styled(682,533,'read-heavy endpoints.”',13,italic=True)
    styled(682,577,'13:16  ·  Ana',11,'#705B49',600)
    styled(682,602,'“Invalidate on writes,',13,italic=True)
    styled(682,623,'with a five-minute TTL.”',13,italic=True)
    o.properties(1044,222,360);o.docs(1044,377,360)
    soft_panel(1044,505,360,274,'Previous conversations',False)
    for i,(title,meta,snippet) in enumerate(CHATS[:3]):
        y=565+i*61
        styled(1060,y,title,12,weight=600);styled(1375,y,'→',13,'#775B46')
        styled(1060,y+22,meta,10,'#777168')
        if i<2:ui.line(1060,y+47,1388,y+47,'#EEEAE4')
    ui.line(1045,744,1403,744,'#E8E4DD')
    ui.rect(1045,745,358,33,'#F7EFE9',3)
    styled(1060,756,'View all 4 conversations  ↗',12,'#674B37',500)
    o.composer()
    return im


def save(im,name):
    ui.p.end();p=o.OUT/name;assert im.save(str(p));print(p)


def modal():
    im=overview();ui.rect(0,0,1440,960,'#52000000')
    x=450;y=250;w=540;h=460
    ui.rect(x-2,y+7,w+4,h,'#18000000',9)
    ui.rect(x,y,w,h,'#FFFFFF',7,'#D5C5B7')
    ui.rect(x+1,y+1,w-2,86,'#D9C4B0',6)
    styled(x+24,y+21,'Previous conversations',20,weight=650)
    styled(x+24,y+54,'Chronicle API review',12,'#584838',500)
    for i,(title,meta,snippet) in enumerate(CHATS):
        yy=y+104+i*65
        if i==0:ui.rect(x+14,yy,w-28,59,'#E4F0F3',5,'#BBDCE5')
        ui.rect(x+26,yy+15,29,29,'#BBDCE5' if i==0 else '#ECEEDF',5)
        ui.icon(x+32,yy+21,'chat','#52656A' if i==0 else '#65634D',17)
        styled(x+70,yy+11,title,13,weight=600)
        styled(x+70,yy+35,meta,10,'#625E57')
        styled(x+w-42,yy+21,'→',14,'#775B46')
        if i>0 and i<3:ui.line(x+70,yy+62,x+w-24,yy+62,'#EEEAE4')
    ui.line(x,y+h-74,x+w,y+h-74)
    styled(x+24,y+h-47,'4 conversations',11,'#777168')
    ui.rect(x+w-111,y+h-55,87,35,'#ECEEDF',5,'#DCDECA')
    styled(x+w-87,y+h-45,'Close',12,weight=500)
    save(im,'overview-a-history.png')

if __name__=='__main__':
    save(overview(),'overview-a-refined.png');modal()
