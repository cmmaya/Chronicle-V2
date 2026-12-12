"""Selected A refinement and embedded previous-conversations dialog, static only."""
import render_overviews as o
ui=o.ui
tabs=o.tabs

CHATS=[('Cache decisions','Fri, Dec 11 · 14:06 · 6 messages','Redis, invalidation and the first endpoint to ship.'),
       ('API review · action items','Fri, Dec 11 · 14:14 · 8 messages','Owners, follow-ups and the next review.'),
       ('Latency baseline','Fri, Dec 11 · 14:22 · 4 messages','How to measure p95 before the rollout.'),
       ('Redis rollout checklist','Fri, Dec 11 · 14:31 · 5 messages','A short implementation and verification checklist.')]


def soft_panel(x,y,w,h,title,link=True):
    # Two restrained 1–3 px shadow layers; palette accents stay pale and local.
    ui.rect(x,y+3,w,h,'#07000000',5)
    ui.rect(x,y+1,w,h,'#05000000',5)
    ui.rect(x,y,w,h,'#FFFFFF',5,'#E0DCD5')
    tint={'Summary':'#EDF5F7','Notes':'#F4F5EC','Transcript':'#F6F0EB',
          'Properties':'#F5F1EC','Documents':'#F8F7F4','Previous conversations':'#F5EEE8'}.get(title,'#F8F7F4')
    ui.rect(x+1,y+1,w-2,43,tint,4)
    ui.text(x+16,y+14,title,14,weight=500)
    if link:ui.text(x+w-62,y+16,'Open →',11,'#625E57')
    ui.line(x+1,y+44,x+w-1,y+44,'#E8E4DD')


def overview():
    im=o.shell();o.panel=soft_panel
    soft_panel(288,222,744,192,'Summary')
    o.lines(304,283,712,['• '+s for s in o.SUMMARY],14,13)
    soft_panel(288,426,366,232,'Notes');o.lines(304,487,334,o.NOTES,13,14)
    soft_panel(666,426,366,232,'Transcript');o.lines(682,487,334,o.TRANSCRIPT,13,14)
    o.properties(1044,222,360);o.docs(1044,377,360)
    soft_panel(1044,505,360,274,'Previous conversations',False)
    for i,(title,meta,snippet) in enumerate(CHATS[:3]):
        y=565+i*61
        ui.text(1060,y,title+'  →',12,weight=500)
        ui.text(1060,y+22,meta,10,'#777168')
        if i<2:ui.line(1060,y+47,1388,y+47,'#EEEAE4')
    ui.line(1045,744,1403,744,'#E8E4DD')
    ui.text(1060,756,'View all 4 conversations  ↗',12,'#625E57')
    o.composer()
    return im


def save(im,name):
    ui.p.end();p=o.OUT/name;assert im.save(str(p));print(p)


def modal():
    im=overview()
    ui.rect(0,0,1440,960,'#52000000')
    x=242;y=104;w=1056;h=750
    ui.rect(x-3,y+10,w+6,h,'#14000000',10)
    ui.rect(x,y,w,h,'#FFFFFF',8,'#D8D2C9')
    ui.text(x+28,y+23,'Previous conversations',21,weight=600)
    ui.text(x+28,y+57,'Chronicle API review · 4 conversations',12,'#777168')
    ui.line(x,y+98,x+w,y+98)
    # Fixed left navigation and read-only preview: only the dialog accepts input.
    ui.rect(x+1,y+99,355,h-177,'#F8F6F2')
    ui.line(x+356,y+99,x+356,y+h-78)
    ui.rect(x+20,y+117,315,34,'#FFFFFF',5,'#E2DED7')
    ui.icon(x+31,y+127,'search',size=14);ui.text(x+56,y+126,'Find a conversation',12,'#777168')
    for i,(title,meta,snippet) in enumerate(CHATS):
        yy=y+168+i*103
        if i==0:ui.rect(x+12,yy,332,94,'#E8F1F3',5,'#C5DDE2')
        ui.text(x+28,yy+12,title,13,weight=500)
        ui.text(x+28,yy+38,meta,10,'#777168')
        tabs.paragraph(x+28,yy+59,294,snippet,11,'#625E57')
    px=x+384;pw=644
    ui.text(px,y+122,'Cache decisions',18,weight=500)
    ui.text(px,y+153,'Fri, Dec 11 · 14:06 · 6 messages',11,'#777168')
    ui.line(px,y+183,px+pw,y+183)
    ui.rect(px,y+204,pw,65,'#F7F4EF',4,'#E8E3DB')
    tabs.paragraph(px+16,y+219,pw-32,'What did we decide about caching, and what should I implement first?',14)
    ui.text(px,y+293,'Chronicle',12,weight=600)
    yy=tabs.paragraph(px,y+324,pw,o.tabs.INTRO,14,weight=500)+14
    yy=tabs.paragraph(px,yy,pw,o.tabs.BODY,13)+16
    for head,body in o.tabs.STEPS:
        yy=tabs.paragraph(px,yy,pw,head,13,weight=500)+2
        yy=tabs.paragraph(px,yy,pw,body,12,'#625E57')+11
    ui.text(px,yy+5,'↗ Transcript · 12:48–14:10     ↗ Notes',11,'#625E57')
    ui.line(x,y+h-78,x+w,y+h-78)
    ui.text(x+28,y+h-47,'Preview only · Open chat to continue this conversation',11,'#777168')
    ui.rect(x+w-244,y+h-57,88,36,'#F7F5F1',5,'#DFDAD1')
    ui.text(x+w-220,y+h-46,'Close',12)
    ui.rect(x+w-144,y+h-57,116,36,'#BBDCE5',5,'#AACCD7')
    ui.text(x+w-121,y+h-46,'Open chat',12,weight=500)
    save(im,'overview-a-history.png')

if __name__=='__main__':
    save(overview(),'overview-a-refined.png');modal()
