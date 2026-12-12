"""BU239 selected A+D direction and illustrative session/chat context.
These are static theme studies, not approved BU240 overview layouts.
"""
import render_previews as ui
from PySide6.QtGui import QImage, QPainter, QColor


def shell(mode, title):
    im=QImage(ui.W,ui.H,QImage.Format.Format_ARGB32);im.fill(QColor('#FFFFFF'))
    ui.p=QPainter(im);ui.p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r,t,ic=ui.rect,ui.text,ui.icon
    r(0,0,252,960,'#F4F1EC');ui.line(252,0,252,960)
    r(20,21,28,28,'#292825',8);t(26,23,'c',20,'#FFFFFF',600)
    t(60,24,'Chronicle',16,weight=600);ic(218,27,'panel',size=17)
    r(16,78,220,40,'#EAE6DF',9)
    ui.pill(19,81,104,'Chat',mode!='session');ui.pill(127,81,106,'Sessions',mode=='session')
    r(16,140,220,38,'#E8E3DB',8);ic(28,150,'plus');t(59,149,'New chat',14,weight=500)
    ic(28,196,'search');t(59,195,'Search conversations',13)
    if mode=='home':
        t(24,254,'Today',11,'#706A62',500)
        for i,s in enumerate(ui.HISTORY[:2]):t(24,288+i*36,s,12)
        t(24,379,'Yesterday',11,'#706A62',500)
        for i,s in enumerate(ui.HISTORY[2:]):t(24,413+i*36,s,12)
    else:
        t(24,254,'THIS SESSION',11,'#706A62',500)
        if mode=='chat':r(16,280,220,38,'#E3DED5',7)
        t(24,291,'Cache decisions',12,weight=500)
        t(24,330,'API review · action items',12)
        t(24,391,'OTHER CONVERSATIONS',11,'#706A62',500)
        for i,s in enumerate([ui.HISTORY[0],ui.HISTORY[1],ui.HISTORY[3]]):t(24,425+i*36,s,12)
    ui.line(22,850,230,850);ic(26,874,'settings');t(57,874,'Settings',13)
    r(23,914,27,27,'#E5DDD2',13);t(29,919,'M',12,weight=500);t(59,919,'Moncho',13);t(182,919,'Local',11,'#706A62')
    ui.line(252,72,1440,72);t(284,28,title,13,'#625E57')
    r(1266,24,7,7,'#638071',3);t(1282,21,'Local workspace',12,'#625E57')
    return im


def button(x,y,w,label):
    ui.rect(x,y,w,34,'#F6F5F2',8,'#E6E3DF');ui.text(x+13,y+9,label,12)


def scope_composer(x,y,w,placeholder):
    r,t=ui.rect,ui.text
    r(x,y,w,116,'#FFFFFF',16,'#C8C2B9');t(x+22,y+20,placeholder,15,'#777168')
    ui.icon(x+21,y+77,'plus',size=19)
    r(x+55,y+72,219,29,'#F4F1EC',7);ui.icon(x+65,y+79,'folder',size=14)
    t(x+87,y+79,'Chronicle API review',12)
    t(x+w-178,y+80,'Local AI  ⌄',12,'#625E57')
    r(x+w-52,y+71,34,34,'#292825',17);ui.icon(x+w-44,y+79,'arrow','#FFFFFF',18)


def save(im,name):
    ui.p.end();path=ui.OUT/name;assert im.save(str(path));print(path)


def home():
    im=shell('home','Workspace / Chat');x=364;w=852
    ui.text(x,277,'Hi Moncho, how should we start exploring?',25,weight=500)
    ui.composer(x,344,w,'A');ui.actions(x,489,w,'A');ui.agenda(x,636,w)
    ui.text(282,927,'Private by default · Your recordings stay on this device',11,'#777168')
    ui.text(1274,927,'Ctrl + Enter to ask',11,'#777168')
    save(im,'selected-home.png')


def session():
    im=shell('session','Sessions / Chronicle API review');t=ui.text;l=ui.line
    t(324,104,'‹  All sessions',12,'#625E57')
    t(324,149,'Chronicle API review',26,weight=500);button(1260,146,104,'Edit details')
    t(324,193,'Fri, Dec 11 · 13:30–14:02 · 32 min · Project / Chronicle',12,'#625E57')
    ui.rect(324,230,7,7,'#638071',3);t(340,225,'Transcript and summary ready',12,'#625E57')
    t(324,265,'Review cache invalidation, API latency and the next implementation steps.',14)
    l(324,310,1364,310)
    for x,s in [(324,'Overview'),(450,'Summary'),(573,'Notes'),(665,'Transcript'),(792,'Documents')]:
        t(x,329,s,13,'#292825' if s=='Overview' else '#625E57',500 if s=='Overview' else 400)
    l(324,363,1364,363);l(324,363,397,363,'#292825')
    t(324,397,'Summary',16,weight=500);t(916,401,'Open summary →',12,'#625E57')
    for i,s in enumerate(['Use a shared Redis cache for read-heavy endpoints.',
                          'Invalidate on writes; keep a five-minute fallback TTL.',
                          'Measure p95 latency before expanding the rollout.']):
        t(324,443+i*29,'•  '+s,14)
    t(324,562,'Notes',15,weight=500);t(916,565,'Open notes →',12,'#625E57')
    t(324,599,'Start with /sessions. Confirm ownership of invalidation hooks.',13,'#625E57')
    t(324,627,'Follow up with Ana before the next review.',13,'#625E57')
    l(1090,397,1090,673)
    t(1122,397,'Documents',14,weight=500)
    ui.icon(1122,438,'folder',size=16);t(1148,438,'api-cache-proposal.pdf',12)
    t(1122,483,'Previous chats',14,weight=500)
    t(1122,524,'Cache decisions  →',12);t(1122,559,'API review · action items  →',12)
    t(324,718,'Ask about this session',14,weight=500)
    scope_composer(324,754,1040,'Ask about decisions, notes or the transcript…')
    t(324,895,'A new question starts a chat scoped to this session.',11,'#777168')
    save(im,'selected-session.png')


def chat():
    im=shell('chat','Chat / Cache decisions');t=ui.text;r=ui.rect
    t(364,108,'‹  Chronicle API review',12,'#625E57');t(364,143,'Cache decisions',21,weight=500)
    button(1053,136,83,'Notes');button(1146,136,104,'Transcript')
    # User message stays compact; assistant text uses a plain reading column.
    r(632,218,618,78,'#F4F1EC',14)
    t(652,237,'What did we decide about caching,',15)
    t(652,262,'and what should I implement first?',15)
    r(364,342,25,25,'#292825',7);t(370,344,'c',17,'#FFFFFF',500)
    t(404,345,'Chronicle',13,weight=600);t(504,346,'From this session',11,'#777168')
    t(404,392,'Use Redis for read-heavy endpoints, starting with /sessions.',16,weight=500)
    t(404,437,'The team agreed to invalidate cached responses on writes and use a',14)
    t(404,462,'five-minute TTL as a fallback. Validate the impact on p95 latency first.',14)
    for i,(head,body) in enumerate([
        ('1. Add the cache to /sessions.','Keep the change narrow so the first rollout is easy to measure.'),
        ('2. Wire up write invalidation.','Confirm the hooks with Ana before enabling the cache.'),
        ('3. Measure, then expand.','Compare p95 latency with the baseline before adding more endpoints.')]):
        y=515+i*74;t(404,y,head,14,weight=500);t(404,y+27,body,13,'#625E57')
    button(404,749,211,'↗  Transcript · 12:48–14:10');button(626,749,155,'↗  Session notes')
    t(404,799,'Copy    ·    Retry',11,'#777168')
    scope_composer(364,828,886,'Ask a follow-up…')
    save(im,'selected-chat.png')

if __name__=='__main__':
    home();session();chat()
