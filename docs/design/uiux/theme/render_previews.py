"""Deterministic static BU239 design studies; no application imports or runtime changes.
Run: QT_QPA_PLATFORM=offscreen .venv312/bin/python docs/design/uiux/theme/render_previews.py
"""
import os
from pathlib import Path
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QPen
from PySide6.QtCore import QRectF, Qt

OUT = Path(__file__).parent
app = QApplication.instance() or QApplication([])
W, H = 1440, 960
HISTORY = ['Compare caching strategies', 'Study: operating systems', 'API review · action items', 'Explain database indexes']
EVENTS = [('10:00', 'Distributed systems', 'Lecture · CS 451', '#BBDCE5'), ('13:30', 'Chronicle API review', 'Project · 30 min', '#D9C4B0'), ('16:00', 'Algorithms study group', 'Study · 60 min', '#ECEEDF')]
p = None

def rect(x,y,w,h,fill,rad=0,border=None):
    p.setPen(QPen(QColor(border),1) if border else Qt.PenStyle.NoPen)
    p.setBrush(QColor(fill)); p.drawRoundedRect(QRectF(x,y,w,h),rad,rad)

def line(x,y,x2,y2,color='#E6E3DF'):
    p.setPen(QPen(QColor(color),1)); p.drawLine(x,y,x2,y2)

def text(x,y,s,size=14,color='#292825',weight=400):
    f=QFont('DejaVu Sans'); f.setPixelSize(size); f.setWeight(QFont.Weight(weight)); p.setFont(f)
    p.setPen(QColor(color)); p.drawText(QRectF(x,y,1300,40),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop,s)

def icon(x,y,kind,color='#5E5B55',size=18):
    p.save();p.translate(x,y);p.scale(size/20,size/20);p.setPen(QPen(QColor(color),1.5));p.setBrush(Qt.BrushStyle.NoBrush)
    if kind=='chat':
        p.drawRoundedRect(QRectF(2,2,16,13),4,4);p.drawLine(5,15,5,19);p.drawLine(5,19,10,15)
    elif kind=='search':
        p.drawEllipse(QRectF(2,2,11,11));p.drawLine(12,12,18,18)
    elif kind=='record':
        p.drawEllipse(QRectF(3,3,14,14));p.setBrush(QColor(color));p.drawEllipse(QRectF(7,7,6,6))
    elif kind=='folder':
        p.drawRoundedRect(QRectF(2,6,16,12),2,2);p.drawLine(2,6,2,3);p.drawLine(2,3,8,3);p.drawLine(8,3,11,6)
    elif kind=='import':
        p.drawLine(10,1,10,13);p.drawLine(6,9,10,13);p.drawLine(10,13,14,9);p.drawLine(2,12,2,18);p.drawLine(2,18,18,18);p.drawLine(18,18,18,12)
    elif kind=='plus':
        p.drawLine(10,3,10,17);p.drawLine(3,10,17,10)
    elif kind=='arrow':
        p.drawLine(10,16,10,3);p.drawLine(4,9,10,3);p.drawLine(10,3,16,9)
    elif kind=='panel':
        p.drawRoundedRect(QRectF(2,3,16,14),2,2);p.drawLine(8,3,8,17)
    elif kind=='settings':
        p.drawEllipse(QRectF(3,3,14,14));p.drawEllipse(QRectF(7,7,6,6))
    else:
        p.drawRoundedRect(QRectF(2,3,16,15),2,2);p.drawLine(2,8,18,8);p.drawLine(6,1,6,5);p.drawLine(14,1,14,5)
    p.restore()

def pill(x,y,w,label,active=False):
    rect(x,y,w,34,'#FFFFFF' if active else '#F0EDE8',8,'#E1DED8' if active else None)
    text(x+15,y+8,label,13,'#292825' if active else '#625E57',500 if active else 400)

def sidebar(width,mode):
    rect(0,0,width,H,'#F4F1EC');line(width,0,width,H)
    rect(20,21,28,28,'#292825',8);text(26,23,'c',20,'#FFFFFF',600)
    text(60,24,'Chronicle',16,weight=600);icon(width-34,27,'panel',size=17)
    if mode=='D':
        text(22,79,'MY WORKSPACE',11,'#706A62',500)
        pill(16,108,110,'Chat',True);pill(132,108,110,'Sessions')
        y=165
    else:
        rect(16,82,width-32,38,'#E8E3DB',8);icon(28,92,'chat');text(59,91,'New chat',14,weight=500)
        icon(28,139,'search');text(59,138,'Search conversations',13);y=207
    text(24,y,'Today',11,'#706A62',500)
    for i,s in enumerate(HISTORY[:2]): text(24,y+34+i*36,s,12)
    text(24,y+125,'Yesterday',11,'#706A62',500)
    for i,s in enumerate(HISTORY[2:]): text(24,y+159+i*36,s,12)
    line(22,H-110,width-22,H-110)
    icon(26,H-86,'settings');text(57,H-86,'Settings',13)
    rect(23,H-46,27,27,'#E5DDD2',13);text(29,H-41,'M',12,weight=500)
    text(59,H-41,'Moncho',13);text(width-70,H-41,'Local',11,'#706A62')

def header(left,mode):
    line(left,72,W,72)
    if mode!='D':
        rect(left+28,19,191,36,'#F3F1ED',9)
        pill(left+31,20,82,'Chat',True);text(left+132,29,'Sessions',13,'#625E57')
    else:
        text(left+32,29,'Workspace / Chat',13,'#625E57')
    rect(W-174,24,7,7,'#638071',3);text(W-158,21,'Local workspace',12,'#625E57')

def composer(x,y,w,variant):
    rect(x,y,w,124,'#FFFFFF',16 if variant!='D' else 10,'#C8C2B9')
    text(x+22,y+21,'Ask anything across your sessions…',16,'#777168')
    icon(x+21,y+82,'plus',size=19)
    rect(x+54,y+77,131,29,'#F4F1EC',7);icon(x+64,y+84,'folder',size=14);text(x+85,y+83,'All sessions',12)
    text(x+w-184,y+85,'Local AI  ⌄',12,'#625E57')
    rect(x+w-52,y+76,34,34,'#292825',17);icon(x+w-44,y+84,'arrow','#FFFFFF',18)

def actions(x,y,w,mode):
    labels=[('record','Record'),('import','Import'),('search','Search sessions'),('folder','Study a folder')]
    widths=[103,105,163,163];total=sum(widths)+24;x+=max(0,(w-total)/2) if mode!='D' else 0
    for i,(kind,label) in enumerate(labels):
        rect(x,y,widths[i],37,'#F6F5F2',8,'#E6E3DF');icon(x+12,y+10,kind,size=16)
        text(x+36,y+10,label,12);x+=widths[i]+8

def agenda(x,y,w,vertical=False):
    text(x,y,'Today',14,weight=600);text(x+58,y+2,'Sat, Dec 12',12,'#777168')
    text(x+w-112,y+2,'+ Next 7 days',12,'#625E57')
    line(x,y+35,x+w,y+35)
    for i,(time,title,meta,c) in enumerate(EVENTS):
        if vertical:
            ex=x;ey=y+56+i*96
            text(ex,ey,time,12,'#625E57');rect(ex+56,ey,3,47,c,1)
            text(ex+72,ey,title,12,weight=500);text(ex+72,ey+24,meta,11,'#777168')
        else:
            cw=w/3;ex=x+i*cw;ey=y+56
            rect(ex,ey+2,3,50,c,1);text(ex+14,ey,time,11,'#777168')
            text(ex+14,ey+22,title,12,weight=500);text(ex+14,ey+44,meta,11,'#777168')

def render(key):
    global p
    im=QImage(W,H,QImage.Format.Format_ARGB32);im.fill(QColor('#FFFFFF'));p=QPainter(im);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    widths={'A':252,'B':224,'C':232,'D':280};left=widths[key]
    if key=='B':
        rect(0,0,64,H,'#EEE9E2');line(64,0,64,H)
        rect(18,22,28,28,'#292825',8);text(24,24,'c',20,'#FFFFFF',600)
        for i,k in enumerate(['chat','folder','calendar','search']):
            if i==0:rect(10,83,44,40,'#DDD5C9',9)
            icon(22,94+i*60,k,size=20)
        icon(22,H-78,'settings',size=20)
        rect(64,0,160,H,'#F8F6F2');line(left,0,left,H)
        text(82,29,'Conversations',12,weight=600);icon(190,29,'plus',size=16)
        text(82,96,'Today',11,'#706A62')
        # Same complete titles, wrapped in narrow history pane.
        for i,parts in enumerate([['Compare caching','strategies'],['Study: operating','systems'],['API review ·','action items'],['Explain database','indexes']]):
            if i==2:text(82,272,'Yesterday',11,'#706A62')
            yy=132+i*62+(44 if i>=2 else 0)
            for j,s in enumerate(parts):text(82,yy+j*19,s,11)
        text(82,H-42,'Moncho · Local',11,'#625E57')
    else:sidebar(left,key)
    header(left,key)
    if key=='A':
        x=left+112;w=852
        text(x,277,'Hi Moncho, how should we start exploring?',25,weight=500)
        composer(x,344,w,key);actions(x,489,w,key);agenda(x,636,w)
    elif key=='B':
        x=left+140;w=792
        text(x+83,275,'Hi Moncho, how should we start exploring?',23,weight=500)
        composer(x,338,w,key);actions(x,486,w,key);agenda(x,654,w)
    elif key=='C':
        x=left+46;w=746
        line(1076,110,1076,H-65)
        text(x,270,'Hi Moncho,',26,weight=500);text(x,307,'how should we start exploring?',26,weight=500)
        composer(x,374,w,key);actions(x,519,w,key)
        agenda(1100,145,310,True)
    else:
        x=left+72;w=1016
        text(x,212,'Hi Moncho, how should we start exploring?',25,weight=500)
        composer(x,322,w,key);actions(x,468,w,key);agenda(x,614,w)
    text(left+30,H-33,'Private by default · Your recordings stay on this device',11,'#777168')
    text(W-166,H-33,'Ctrl + Enter to ask',11,'#777168')
    p.end();path=OUT/f'option-{key.lower()}.png';assert im.save(str(path));print(path)

if __name__=='__main__':
    for key in 'ABCD':render(key)
