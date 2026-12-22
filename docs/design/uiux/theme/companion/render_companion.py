"""Static 420x760 companion studies, no application imports."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import render_previews as ui
import render_tabs as tabs
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QPen,QPainterPath
from PySide6.QtCore import QRectF,Qt
OUT=Path(__file__).parent


def label(x,y,s,size=13,color='#292825',weight=400,italic=False):
    f=QFont('DejaVu Sans');f.setPixelSize(size);f.setWeight(QFont.Weight(weight));f.setItalic(italic)
    ui.p.setFont(f);ui.p.setPen(QColor(color));ui.p.drawText(QRectF(x,y,390,40),Qt.AlignmentFlag.AlignTop|Qt.AlignmentFlag.AlignLeft,s)


def solid_icon(x,y,kind,color='#625E57',size=20,cutout='#F4F1EC'):
    p=ui.p;p.save();p.translate(x,y);p.scale(size/20,size/20)
    p.setPen(QPen(QColor(color),2.4,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
    p.setBrush(QColor(color))
    path=QPainterPath()
    if kind=='home':
        for i,(xx,yy) in enumerate([(2,9),(10,2),(18,9),(16,9),(16,18),(12,18),(12,12),(8,12),(8,18),(4,18),(4,9)]):
            path.moveTo(xx,yy) if i==0 else path.lineTo(xx,yy)
        path.closeSubpath();p.setPen(Qt.PenStyle.NoPen);p.drawPath(path)
    elif kind=='pin':
        for i,(xx,yy) in enumerate([(5,2),(15,2),(13,5),(13,10),(16,13),(11,13),(10,19),(9,13),(4,13),(7,10),(7,5)]):
            path.moveTo(xx,yy) if i==0 else path.lineTo(xx,yy)
        path.closeSubpath();p.setPen(Qt.PenStyle.NoPen);p.drawPath(path)
    elif kind=='notes':
        path.moveTo(4,2);path.lineTo(12,2);path.lineTo(16,6);path.lineTo(16,18);path.lineTo(4,18);path.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen);p.drawPath(path)
        p.setPen(QPen(QColor(cutout),1.3,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        for yy in [8,11,14]:p.drawLine(7,yy,13,yy)
    elif kind=='transcript':
        p.setPen(Qt.PenStyle.NoPen)
        for yy in [3,9,15]:p.drawRoundedRect(QRectF(2,yy,3,3),.5,.5);p.drawRoundedRect(QRectF(8,yy,11,3),.7,.7)
    elif kind=='chat':
        p.setPen(Qt.PenStyle.NoPen);p.drawRoundedRect(QRectF(2,2,17,13),3,3)
        path.moveTo(5,13);path.lineTo(5,19);path.lineTo(11,13);path.closeSubpath();p.drawPath(path)
        p.setPen(QPen(QColor(cutout),1.8,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
        p.drawLine(7,8,7,8);p.drawLine(11,8,11,8);p.drawLine(15,8,15,8)
    elif kind=='plus':p.drawLine(10,4,10,16);p.drawLine(4,10,16,10)
    elif kind=='arrow':p.drawLine(10,17,10,3);p.drawLine(4,9,10,3);p.drawLine(10,3,16,9)
    elif kind=='close':p.drawLine(6,6,14,14);p.drawLine(14,6,6,14)
    elif kind=='minimize':p.drawLine(5,11,15,11)
    p.restore()


def shell(active):
    im=QImage(420,760,QImage.Format.Format_ARGB32);im.fill(QColor('#F4F1EC'))
    ui.p=QPainter(im);ui.p.setRenderHint(QPainter.RenderHint.Antialiasing)
    ui.rect(0,0,420,760,'#F4F1EC',8,'#D8D0C5')
    # Simple live controls: stop, elapsed time, home, pin and native window controls.
    ui.rect(14,12,72,31,'#EEDCD3',5,'#D9B9AA');ui.rect(26,23,9,9,'#8E4D3D',2)
    label(43,20,'Stop',12,'#733F34',600);label(96,21,'18:42',12,'#625E57',500)
    # Solid/heavier icons on the toolbar surface, without button backgrounds.
    solid_icon(213,18,'home',size=20)
    solid_icon(256,18,'pin',size=19)
    solid_icon(332,17,'minimize',size=20)
    solid_icon(380,17,'close',size=20)
    label(20,70,'Distributed systems',23,weight=650)
    ui.rect(20,108,57,24,'#ECEEDF',4);label(31,114,'Today',10,'#585A45',500)
    ui.rect(299,116,6,6,'#638071',3);label(313,112,'Local',11,'#625E57')
    accent={'Notes':'#ECEEDF','Transcript':'#D9C4B0','Chat':'#BBDCE5'}[active]
    ui.rect(12,152,396,506,'#08000000',5)
    ui.rect(12,150,396,506,'#FFFFFF',5,'#DCD6CD')
    # View colour belongs only to the top toolbar; reading surfaces stay white.
    ui.rect(13,151,394,49,accent,4)
    # Compact icon group; selected state uses weight/contrast and an underline.
    for i,name in enumerate(['Notes','Transcript','Chat']):
        xx=27+i*34
        color='#292825' if name==active else '#777168'
        solid_icon(xx+8,165,{'Notes':'notes','Transcript':'transcript','Chat':'chat'}[name],color,19,accent)
        if name==active:ui.rect(xx+8,190,19,2,color,1)
        if name=='Chat' and active!='Chat':ui.rect(xx+27,163,4,4,'#625E57',2)
    ui.line(13,200,407,200,'#E4DED5')
    ui.rect(16,675,388,67,'#FAF9F7',6,'#DED8CF')
    label(30,687,'Ask this session…',13,'#777168')
    solid_icon(28,716,'plus',size=18)
    solid_icon(367,708,'arrow',size=21)
    return im


def notes():
    im=shell('Notes')
    label(30,215,'Consensus & replication',17,weight=600)
    label(30,245,'Lecture notes · saved on this device',10,'#777168',italic=True)
    y=285
    for lead,body in [('The problem','Replicas must agree on one ordered log, even when messages arrive late.'),
                      ('Raft in practice','A leader coordinates writes. A majority must acknowledge each committed entry.'),
                      ('Remember','A timeout is a suspicion of failure, not proof that a node is down.')]:
        label(30,y,lead,12,'#49473F',600)
        y=tabs.paragraph(30,y+24,356,body,13)+23
    ui.rect(30,546,356,53,'#F8F7F4',4)
    label(42,557,'Revisit after class',11,'#49473F',600)
    label(42,577,'What happens during a network partition?',11,'#625E57',italic=True)
    ui.line(30,615,386,615,'#EEEAE3');label(30,633,'Saved just now',10,'#777168')
    ui.rect(302,624,84,25,'#F1EFEB',4);label(318,630,'Enhance',11,'#585A45',500)
    return im


def transcript():
    im=shell('Transcript')
    label(30,213,'Live transcript',14,weight=600);label(30,238,'Following the latest speech',10,'#777168',italic=True)
    rows=[('17:26','Lecturer','A timeout tells us that a node might be unavailable. It does not prove the node has failed.'),
          ('17:51','Moncho','So during a partition, can both sides accept writes?'),
          ('18:04','Lecturer','Only the side that can reach a majority can commit new entries. The minority has to wait.')]
    y=274
    for time,name,body in rows:
        fill='#F6F5F2' if name=='Moncho' else '#FFFFFF'
        height=114 if name=='Lecturer' else 92
        ui.rect(30,y,356,height,fill,4,'#E3DFD8')
        label(42,y+12,name,11,'#625E57',600)
        label(330,y+12,time,10,'#777168')
        tabs.paragraph(42,y+39,332,body,13)
        y+=height+12
    label(30,634,'Listening · microphone + system audio',10,'#625E57')
    return im


def chat():
    im=shell('Chat')
    ui.rect(30,214,356,37,'#F6F5F2',4)
    label(42,226,'Heard in lecture · 17:51',11,'#625E57',500)
    ui.rect(30,266,356,70,'#F6F2EC',4,'#E8E0D6')
    tabs.paragraph(42,280,332,'During a partition, can both sides accept writes?',14)
    label(30,359,'Chronicle',13,weight=600)
    label(122,361,'From this session',10,'#777168')
    y=tabs.paragraph(30,394,356,'Only the side with a majority can commit new writes.',15,weight=500)+17
    y=tabs.paragraph(30,y,356,'This prevents two leaders from committing conflicting entries. The minority waits until it can reconnect.',13)+20
    ui.rect(30,y,356,58,'#FFFFFF',4)
    label(42,y+11,'Key idea',11,'#49473F',600)
    label(42,y+32,'Safety first; availability may be reduced.',11,'#625E57',italic=True)
    label(30,y+78,'↗ Transcript · 18:04',11,'#625E57',500)
    label(30,633,'Copy    ·    Retry',10,'#777168')
    return im


def render():
    images=[]
    for name,fn in [('notes',notes),('transcript',transcript),('chat',chat)]:
        im=fn();ui.p.end();p=OUT/f'companion-{name}.png';assert im.save(str(p));images.append(im);print(p)
    board=QImage(1324,820,QImage.Format.Format_ARGB32);board.fill(QColor('#EAE6DF'))
    p=QPainter(board);p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i,im in enumerate(images):p.drawImage(16+i*436,42,im)
    f=QFont('DejaVu Sans');f.setPixelSize(12);f.setWeight(QFont.Weight.DemiBold);p.setFont(f);p.setPen(QColor('#625E57'))
    for i,name in enumerate(['Notes · default','Transcript · live','Chat · session answers']):p.drawText(20+i*436,27,name)
    p.end();assert board.save(str(OUT/'companion-views.png'))

if __name__=='__main__':render()
