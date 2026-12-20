import os,math,sys,hashlib,json,threading,subprocess,signal,time
from pathlib import Path
from PIL import Image,ImageFont
from gz.transport13 import Node
from gz.msgs10.image_pb2 import Image as Msg
from xml.etree import ElementTree as ET
import itertools
os.environ.update(GZ_PARTITION="rbw_vision_ab_613",LIBGL_ALWAYS_SOFTWARE="1",GALLIUM_DRIVER="llvmpipe",LP_NUM_THREADS="6")
if Path("../truth.json").exists() or any(Path("../scenes").glob("*.png")):
 raise SystemExit("Frozen set exists. Repeat in a fresh sibling layout with empty scenes/ and sim/ directories.")
Path("../scenes").mkdir(exist_ok=True)
src=next((Path.home()/"rbot-guarded/src").rglob("small_warehouse.sdf"))
tree=ET.parse(src)
world=tree.find("world")
for m in world.findall("model"):
 if m.get("name")!="ground_plane":world.remove(m)
for light in world.findall("light"):light.find("cast_shadows").text="false"
cases=[[],[("box","brown","PK42")],[("crate","red","RX17")],[("crate","blue",None)],[("unknown obstruction","orange",None)],[("crate","green","GH34"),("crate","blue","BX82")],[("crate","yellow","YT59"),("crate","red","RC73")],[("box","brown",None)]]
names="b41d9 8c2f4 f5a13 25dd0 49ac1 d75e4 a5c23 06efa".split()
colors=dict(red=".87 .04 .03",green=".02 .66 .14",blue=".02 .23 .9",orange="1 .32 .03",yellow=".97 .75 .02",brown=".62 .35 .15")
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",19)
rows={}
for j,objects in enumerate(cases):
 y=j*18
 parts=[]
 def box(x,l,z,a,b,c,color):
  parts.append(f"""<visual name="v{len(parts)}"><pose>{x} {l} {z} 0 0 0</pose><geometry><box><size>{a} {b} {c}</size></box></geometry><material><ambient>{color} 1</ambient><diffuse>{color} 1</diffuse></material></visual>""")
 gray=".54 .58 .61"
 dark=".12 .18 .24"
 box(4,0,-.05,10,12,.1,".38 .41 .43")
 box(8,0,2,.1,12,4,gray)
 for sign in [-1,1]:
  box(4,sign*4,2,9,.1,4,gray)
  for x in [2,4,6,7.7]:
   box(x,sign*2.35,1.6,.1,.12,3.2,dark)
  for z in [.22,1.3,2.45]:
   box(5,sign*2.85,z,6,1,.09,".77 .34 .08")
  box(4,sign*1.34,.008,8,.065,.01,".91 .72 .07")
 targets=[]
 for k,(kind,color,label) in enumerate(objects):
  l=(.64 if k==0 else -.64) if len(objects)==2 else 0
  col=colors[color]
  if kind.startswith("unknown"):
   for n in range(5):box(2.4,l+.15*math.sin(n*1.5),.14+.245*n,.8,.62,.25,col)
  else:
   box(2.4,l,.6,.8,1,1.2,col)
   if kind=="crate":
    for z in [.08,1.11]:box(2.38,l,z,.86,1.04,.09,col)
    for t in [-.45,.45]:box(1.982,l+t,.60,.06,.07,1.1,col)
    box(1.99,l,.97,.04,.31,.065,dark)
   else:box(1.994,l,.6,.01,.1,1.2,".83 .62 .34")
   box(1.965,l,.65,.025,.79,.32,".98 .98 .98")
   if label:
    mask=font.getmask(label,mode="1")
    w,h=mask.size
    for v in range(h):
     for val,group in itertools.groupby(range(w),lambda u:bool(mask[v*w+u])):
      g=list(group)
      if val:box(1.948,l+(w/2-(g[0]+g[-1]+1)/2)*.011,.65+(h/2-v-.5)*.011,.01,len(g)*.011,.0111,".005 .005 .005")
  center=480-300*l
  targets.append(dict(object_class=kind,color=color,id=label,region_xyxy=[int(center-170),96,int(center+170),520]))
 topic="/vision/"+names[j]
 world.append(ET.fromstring(f"""<model name="cell{j}"><static>true</static><pose>0 {y} 0 0 0 0</pose><link name="body">{"".join(parts)}<sensor name="cam" type="camera"><pose>0 0 .8 0 0 0</pose><always_on>true</always_on><update_rate>2</update_rate><topic>{topic}</topic><camera><horizontal_fov>{2*math.atan(.8)}</horizontal_fov><image><width>960</width><height>540</height><format>R8G8B8</format></image><clip><near>.05</near><far>10</far></clip></camera></sensor></link></model>"""))
 rows[names[j]+".png"]=dict(target=targets[0] if targets else dict(object_class=None,color=None,id=None,region_xyxy=[310,96,650,520]),adjacent=targets[1:],topic=topic)
tree.write("views.sdf")
node=Node()
done=threading.Event()
def cb(key):
 def receive(m):
  row=rows[key]
  if "sha256" in row or m.header.stamp.sec<1:return
  assert len(m.data)==960*540*3
  path=Path("../scenes")/key
  Image.frombytes("RGB",(960,540),m.data).save(path)
  row.update(source_ns=m.header.stamp.sec*10**9+m.header.stamp.nsec,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
  if all("sha256" in r for r in rows.values()):done.set()
 return receive
for k,v in rows.items():node.subscribe(Msg,v["topic"],cb(k))
p=subprocess.Popen(["gz","sim","-s","-r","views.sdf"],stdout=open("gazebo.log","w"),stderr=subprocess.STDOUT,start_new_session=True)
try:
 assert done.wait(75),rows.keys()
 Path("../truth.json").write_text(json.dumps(dict(width=960,height=540,repeat="From sim in WSL with ROS Jazzy sourced run python3 capture.py in an unused partition rbw_vision_ab_613. Static visual targets. First target is left when paired. Regions are approximate pixel ROIs.",world_sha256=hashlib.sha256(Path("views.sdf").read_bytes()).hexdigest(),images=rows),indent=2))
finally:
 if p.poll() is None:
  os.killpg(p.pid,signal.SIGINT)
  try:p.wait(12)
  except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGTERM);p.wait(10)
