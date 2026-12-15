import sys,json,math
sys.path.insert(0,'/home/user/rittanalyse/segmentsok/pipeline')
from pathlib import Path
import hent_data as h
cx,cy=h.sentrum_utm();R=30000
bb=f"{int(cx-R)},{int(cy-R)},{int(cx+R)},{int(cy+R)}"
ut=Path('/root/segdata/rolig');ut.mkdir(exist_ok=True)
(ut/'bbox.txt').write_text(bb)
u={"kartutsnitt":bb,"srid":5973,"antall":1000}
h.hent_sider(f"{h.NVDB}/vegnett/api/v4/veglenkesekvenser/segmentert",{**u,"trafikantgruppe":"K","typeveg":"enkelBilveg,kanalisertVeg"},ut/'veglenker.jsonl')
h.hent_sider(f"{h.NVDB}/vegobjekter/api/v4/vegobjekter/540",{**u,"inkluder":"egenskaper,lokasjon"},ut/'adt.jsonl')
h.hent_sider(f"{h.NVDB}/vegobjekter/api/v4/vegobjekter/105",{**u,"inkluder":"egenskaper,lokasjon"},ut/'fart.jsonl')
h.hent_sider(f"{h.NVDB}/vegnett/api/v4/veglenkesekvenser/segmentert",{**u,"trafikantgruppe":"G"},ut/'gs.jsonl')
