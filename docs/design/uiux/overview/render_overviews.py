"""Three owner-requested static overview proposals. No runtime application imports."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'theme'))
import render_previews as ui
import render_selected as selected
import render_tabs as tabs

OUT=Path(__file__).parent
SUMMARY=['Use Redis for read-heavy endpoints, starting with /sessions.',
         'Invalidate on writes; keep a five-minute fallback TTL.',
         'Measure p95 latency before expanding the rollout.']
NOTES=['Start with /sessions. Confirm ownership of invalidation hooks.',
       'Follow up with Ana before the next review.']
TRANSCRIPT=['12:48 · Moncho: “Let’s use Redis for the read-heavy endpoints.”',
            '13:16 · Ana: “Invalidate on writes, with a five-minute TTL.”']


def panel(x,y,w,h,title,link=True):
    ui.rect(x,y,w,h,'#FFFFFF',4,'#E2DED7')
    ui.text(x+16,y+14,title,14,weight=500)
    if link:ui.text(x+w-62,y+16,'Open →',11,'#625E57')
    ui.line(x+16,y+44,x+w-16,y+44)


def lines(x,y,w,items,size=13,gap=9):
    for s in items:y=tabs.paragraph(x,y,w,s,size)+gap
    return y


def properties(x,y,w,h=143):
    panel(x,y,w,h,'Properties',False)
    for i,(name,value) in enumerate([('Date','Fri, Dec 11 · 13:30'),('Duration','32 min'),('Folder','Project / Chronicle'),('Speakers','Moncho, Ana')]):
        ui.text(x+16,y+56+i*20,name,11,'#777168');ui.text(x+90,y+56+i*20,value,11)


def docs(x,y,w,h=116):
    panel(x,y,w,h,'Documents')
    for i,s in enumerate(['api-cache-proposal.pdf','endpoint-latency.csv']):
        ui.icon(x+16,y+59+i*25,'folder',size=14);ui.text(x+39,y+58+i*25,s,12)


def chats(x,y,w,h=122):
    panel(x,y,w,h,'Previous chats',False)
    for i,s in enumerate(['Cache decisions  →','API review · action items  →']):ui.text(x+16,y+59+i*27,s,12)


def composer():
    x=288;y=838;w=1116
    ui.text(x,809,'Ask about this session',12,weight=500)
    ui.rect(x,y,w,74,'#FAF9F7',5,'#E4E0D9')
    ui.text(x+14,y+11,'Ask about decisions, notes or the transcript…',14,'#777168')
    ui.icon(x+12,y+46,'plus',size=16);ui.text(x+40,y+47,'Scope: Chronicle API review  ⌄',11,'#625E57')
    ui.text(x+w-133,y+47,'Local AI  ⌄',10,'#625E57')
    ui.rect(x+w-38,y+39,26,26,'#E6E1D8',5);ui.icon(x+w-33,y+44,'arrow','#49443B',16)
    ui.text(x,925,'Sending starts a new session chat · Open a previous chat to resume it',10,'#777168')


def shell():
    im=selected.shell('session','');tabs.compact_scope()
    ui.rect(252,49,1188,911,'#F1F0EC')
    ui.rect(264,60,1164,888,'#FFFFFF',4,'#DDD9D2')
    ui.text(288,80,'‹  All sessions',11,'#625E57')
    ui.text(288,111,'Chronicle API review',24,weight=600)
    ui.rect(1156,113,7,7,'#638071',3);ui.text(1172,108,'Transcript + summary ready',11,'#625E57')
    ui.text(288,154,'Review cache invalidation, API latency and the next implementation steps.',13)
    ui.rect(1323,147,81,29,'#F6F5F2',4,'#E6E3DF');ui.text(1338,155,'Edit',12)
    ui.line(288,198,1404,198)
    return im


def render(key):
    im=shell()
    if key=='A':
        # Large reading area with a compact information rail.
        panel(288,222,744,192,'Summary')
        lines(304,283,712,['• '+s for s in SUMMARY],14,13)
        panel(288,426,366,232,'Notes');lines(304,487,334,NOTES,13,14)
        panel(666,426,366,232,'Transcript');lines(682,487,334,TRANSCRIPT,13,14)
        properties(1044,222,360);docs(1044,377,360);chats(1044,505,360)
    elif key=='B':
        # Equal emphasis on the three sources; properties in a slim row.
        for x,name,value in [(288,'Date','Fri, Dec 11 · 13:30'),(580,'Duration','32 min'),(780,'Folder','Project / Chronicle'),(1125,'Speakers','Moncho, Ana')]:
            ui.text(x,222,name,10,'#777168');ui.text(x,242,value,12)
        for x,title,items in [(288,'Summary',SUMMARY),(664,'Notes',NOTES),(1040,'Transcript',TRANSCRIPT)]:
            panel(x,288,364,264,title);lines(x+16,349,332,items,13,15)
        docs(288,564,552,122);chats(852,564,552,122)
    else:
        # Short rows minimize movement between sources; a narrow rail remains fixed.
        for y,title,items in [(222,'Summary',SUMMARY),(378,'Notes',NOTES),(513,'Transcript',TRANSCRIPT)]:
            height=144 if title=='Summary' else 123
            ui.rect(288,y,744,height,'#FFFFFF',4,'#E2DED7')
            ui.text(304,y+16,title,14,weight=500);ui.text(304,y+47,'Open →',11,'#625E57')
            ui.line(418,y+16,418,y+height-16)
            lines(436,y+16,576,items,13,9)
        properties(1044,222,360);docs(1044,377,360);chats(1044,505,360)
    composer();ui.p.end();path=OUT/f'overview-{key.lower()}.png';assert im.save(str(path));print(path)

if __name__=='__main__':
    for key in 'ABC':render(key)
