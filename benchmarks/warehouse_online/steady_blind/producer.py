import os,math,sys,hashlib,json,threading,subprocess,signal,time
from pathlib import Path
from PIL import Image,ImageFont
from gz.transport13 import Node
from gz.msgs10.image_pb2 import Image as Msg
from xml.etree import ElementTree as ET
import itertools
os.environ.update(GZ_PARTITION="rbw_steady_74029",LIBGL_ALWAYS_SOFTWARE="1",GALLIUM_DRIVER="llvmpipe",LP_NUM_THREADS="6")
if Path("../truth.json").exists() or any(Path("../scenes").glob("*.png")):
 raise SystemExit("Frozen set exists. Repeat in a fresh sibling layout with empty scenes/ and sim/ directories.")
Path("../scenes").mkdir(exist_ok=True)
src=next((Path.home()/"rbot-guarded/src").rglob("small_warehouse.sdf"))
tree=ET.parse(src)
world=tree.find("world")
for m in world.findall("model"):
 if m.get("name")!="ground_plane":world.remove(m)
variant=json.loads(Path(__file__).with_name("variants.json").read_bytes())[Path.cwd().parent.name]
carton_yaw=float(variant["yaw"])
rig_x=float(variant.get("rig_x",-1.25))
if not all(map(math.isfinite,(carton_yaw,rig_x))) or variant.get("shift",0)!=0:
 raise ValueError("Expected finite yaw and rig_x with centered print")
world.find("light/diffuse").text=variant["light"]+" 1"
for light in world.findall("light"):light.find("cast_shadows").text="false"
world.find("physics/real_time_factor").text="1.0"
cases={4:[("box","brown",code) for code in variant["ids"]]}
colors=dict(red=".87 .04 .03",green=".02 .66 .14",blue=".02 .23 .9",orange="1 .32 .03",yellow=".97 .75 .02",brown=variant["brown"])
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",variant["font"])
rows={}
bay=int(sys.argv[1])
for j,objects in [(bay,cases[bay])]:
 y=j*18
 parts=[]
 assembly=False
 def box(x,l,z,a,b,c,color):
  # Rebase the entire rigid assembly on the package center, including ink.
  if j==4 and assembly:
   x-=2.4
   z-=.6
  parts.append(f"""<visual name="v{len(parts)}"><pose>{x} {l} {z} 0 0 0</pose><geometry><box><size>{a} {b} {c}</size></box></geometry><material><ambient>{color} 1</ambient><diffuse>{color} 1</diffuse></material></visual>""")
 gray=".54 .58 .61"
 dark=".12 .18 .24"
 box(4,0,-.05,10,12,.1,".38 .41 .43")
 box(8,0,2,.1,12,4,gray)
 if "--quad" in sys.argv:
  box(-4,0,2,.1,10,4,gray)
  for ypost in (-1,1):box(-3.9,ypost,1,.15,.18,2,".82 .42 .11")
 for sign in [-1,1]:
  box(4,sign*4,2,9,.1,4,gray)
  for x in [2,4,6,7.7]:
   box(x,sign*2.35,1.6,.1,.12,3.2,dark)
  for z in [.22,1.3,2.45]:
   box(5,sign*2.85,z,6,1,.09,".77 .34 .08")
  box(4,sign*1.34,.008,8,.065,.01,".91 .72 .07")
  for n in range(5):
   for h in range(2):
    color=[".56 .32 .14",".25 .35 .46",".68 .55 .38"][(n+h+sign)%3]
    box(2.6+n*1.05,sign*2.89,.65+h*1.08,.84,.74,.74,color)
    box(2.17+n*1.05,sign*2.89,.65+h*1.08,.03,.09,.74,".75 .65 .48")
  box(3.1,sign*1.62,.39,.84,.65,.78,".57 .39 .22")
  box(3.1,sign*1.62,.8,.9,.72,.06,dark)
  for col in range(3):
   for layer in range(2):
    box(4.2+col*.78,sign*1.78,.38+layer*.65,.72,.8,.63,".42 .25 .12" if layer else ".65 .53 .37")
    box(3.835+col*.78,sign*1.78,.38+layer*.65,.018,.08,.63,".79 .7 .5")
  for line in range(9):
   box(1+line*.78,sign*1.09,.013,.42,.045,.015,".95 .94 .82")
  for x in [1.9,4.5,6.3]:
   box(x,sign*2.28,1.52,.06,.08,3.04,".08 .21 .42")
   for h in range(4):box(x-.04,sign*2.28,.25+h*.23,.03,.09,.09,".95 .62 .03")
  if j!=4:
   box(1.52,sign*1.17,.44,.48,.58,.87,".32 .43 .46")
   box(1.52,sign*1.17,.87,.55,.61,.06,dark)
  # Strapped pallet behind the crossing, packing bench and aisle bollards.
  for offset in [-.3,0,.3]:
   box(5.6+offset,sign*.94,.085,.19,.73,.17,".60 .43 .23")
  box(5.6,sign*.94,.56,.87,.68,.78,".49 .33 .18")
  for strap in [-.21,.21]:
   box(5.155,sign*.94+strap,.56,.02,.035,.8,".1 .19 .25")
  box(5.14,sign*.94,.65,.01,.31,.15,".92 .92 .88")
  for post in (.72,6.85):
   box(post,sign*1.62,.43,.17,.17,.86,".85 .59 .08")
   for level in (.25,.62):box(post,sign*1.62,level,.18,.18,.07,dark)
  box(.15,sign*2.6,.96,1.1,.7,.10,".35 .4 .45")
  for leg in (-.26,.56):box(leg,sign*2.6,.46,.08,.45,.92,dark)
 static=parts
 assembly=True
 parts=[]
 targets=[]
 for k,(kind,color,label) in enumerate(objects):
  if k: first=parts; parts=[]
  l=0
  col=colors[color]
  if kind.startswith("unknown"):
   for n in range(5):box(2.4,l+.11*math.sin(n*1.5) if n!=2 else 0,.14+.245*n,.8,(.72 if n==2 else .44),.25,col)
  else:
   box(2.4,l,.6,.8,1,1.2,col)
   if kind=="crate":
    for z in [.08,1.11]:box(2.38,l,z,.86,1.04,.09,col)
    for t in [-.45,.45]:box(1.982,l+t,.60,.06,.07,1.1,col)
    box(1.99,l,.97,.04,.31,.065,dark)
   else:box(1.994,l,.6,.01,.1,1.2,".83 .62 .34")
   for side in (-1,1):
    box(1.991,l+side*.44,.60,.012,.033,1.18,".51 .30 .15")
   # Label and strokes share the carton centerline.
   box(1.965,l,.65,.025,.79,.32,".98 .98 .98")
   if label:
    mask=font.getmask(label,mode="1")
    w,h=mask.size
    for v in range(h):
     for val,group in itertools.groupby(range(w),lambda u:bool(mask[v*w+u])):
      g=list(group)
      if val:box(1.948,l+(w/2-(g[0]+g[-1]+1)/2)*.011,.65+(h/2-v-.5)*.011,.01,len(g)*.011,.0111,".005 .005 .005")
 def model(name,visuals,x,l,speed=None,extras=""):
  yaw=z=0.
  if j==4 and name in ("item","itemB"):
   x,z,yaw=2.4,.6,carton_yaw
   # VelocityControl consumes body coordinates. Keep world velocity (0,1,0).
   speed=f"{math.sin(yaw)} {math.cos(yaw)}"
  plugin="" if speed is None else f"""<plugin filename="gz-sim-velocity-control-system" name="gz::sim::systems::VelocityControl"><initial_linear>{speed} 0</initial_linear></plugin>"""
  world.append(ET.fromstring(f"""<model name="{name}{j}"><static>{str(speed is None).lower()}</static><pose>{x} {y+l} {z} 0 0 {yaw}</pose><link name="body"><gravity>false</gravity>{"".join(visuals)}{extras}</link>{plugin}</model>"""))
 model("bay",static,0,0)
 if j==4:
  model("item",first,0,-1.45,"0 1")
  model("itemB",parts,0,-3.55,"0 1")
 elif objects:model("item",parts,0,-2.5 if j==1 else 0,"0 1" if j==1 else None)
 common="<pose>0 0 .70 0 0 0</pose><always_on>true</always_on><update_rate>10</update_rate>"
 model("rig",[], rig_x, (-.34 if j==2 else .29 if j==3 else 0),".32 0",f"""<sensor name="rgbd" type="rgbd_camera">{common}<topic>/vm{j}</topic><camera><horizontal_fov>{2*math.atan(.8)}</horizontal_fov><image><width>960</width><height>540</height><format>R8G8B8</format></image><clip><near>.08</near><far>12</far></clip></camera></sensor>
 <sensor name="scan" type="gpu_lidar">{common}<topic>/line{j}</topic><lidar><scan><horizontal><samples>721</samples><resolution>1</resolution><min_angle>-1.57079633</min_angle><max_angle>1.57079633</max_angle></horizontal></scan><range><min>.08</min><max>12</max><resolution>.001</resolution></range></lidar></sensor>""")
# Keep the front optical origin fixed. Side offsets are relative to that origin.
views={}
width,height=960,540
if "--quad" in sys.argv:
 views={"left":(-.25,.24,math.pi/2),"right":(-.25,-.24,-math.pi/2),"rear":(-.50,0,math.pi)}
 link=world.find(f"./model[@name='rig{bay}']/link")
 width,height=480,270
 link.find("sensor/camera/image/width").text=str(width)
 link.find("sensor/camera/image/height").text=str(height)
 for name,(x,y,yaw) in views.items():
  link.append(ET.fromstring(f"""<sensor name="{name}" type="camera"><pose>{x} {y} .70 0 0 {yaw}</pose>
   <always_on>true</always_on><update_rate>10</update_rate><topic>/quad/{name}</topic>
   <camera><horizontal_fov>1.45</horizontal_fov><image><width>320</width><height>192</height>
   <format>R8G8B8</format></image><clip><near>.08</near><far>12</far></clip></camera></sensor>"""))
tree.write("motion.sdf")
from gz.msgs10.laserscan_pb2 import LaserScan
from gz.msgs10.pose_v_pb2 import Pose_V
import numpy as np
lower=0
node=Node()
import queue,uuid
from track import Tracker,observe
session=uuid.uuid4().hex
tracker=Tracker(session)
events=queue.Queue()
pack={}
bounds={}
received={}
import io

class Payload:
 """Read-only path adapter so observe verifies the exact in-memory wire bytes."""
 def __init__(self, blobs, path=Path(".")):
  self.blobs=blobs
  self.path=path
  self.name=path.name
 def __truediv__(self,name):
  return Payload(self.blobs,self.path/name)
 def read_bytes(self):
  try:return self.blobs[self.path]
  except KeyError:raise FileNotFoundError(self.path)

from concurrent.futures import ThreadPoolExecutor

def encode_rgb(data):
 buf=io.BytesIO()
 Image.frombytes("RGB",(width,height),data).save(buf,format="PNG",compress_level=1)
 return buf,time.monotonic_ns()

encoder=ThreadPoolExecutor(max_workers=1)
encoded={}
pending={}
capture_lock=threading.Lock()
poses={}
def stamp(m):return m.header.stamp.sec*10**9+m.header.stamp.nsec
def pose(m):
 for p in m.pose:
  if p.name.startswith(("item","rig")): poses.setdefault(p.name,{})[stamp(m)]=((p.position.x,p.position.y,p.position.z),(p.orientation.x,p.orientation.y,p.orientation.z,p.orientation.w))
node.subscribe(Pose_V,"/world/small_warehouse/dynamic_pose/info",pose)
def cb(j,key):
 def receive(m):
  bound_at_entry=lower
  arrival=time.monotonic_ns()
  t=stamp(m)
  if 500000000<=t<=4400000000:
   with capture_lock:
    group=pack.setdefault((j,t),{})
    if key in group:return
    group[key]=m
    if key=="image":encoded[j,t]=encoder.submit(encode_rgb,m.data)
    received.setdefault(t,{})[key]=arrival
    stamps=bounds.setdefault(t,{})
    stamps[key]=bound_at_entry
    if len(group)==3+len(views):
     events.put((t,time.monotonic_ns(),min(stamps.values())))
 return receive
for j in [bay]:
 for k in ["image","depth_image"]:node.subscribe(Msg,f"/vm{j}/{k}",cb(j,k))
 for name in views:node.subscribe(Msg,f"/quad/{name}",cb(j,name))
 node.subscribe(LaserScan,f"/line{j}",cb(j,"scan"))

for _ in range(12):
 input()
 print(time.monotonic_ns(),flush=True)
input()
lower=0
def heartbeat():
 global lower
 while True:
  line=os.read(0,4096)
  if not line:return
  for char in line:
   if char==10:
    lower=int(buf)
    buf.clear()
   else:buf.append(char)
buf=bytearray()
threading.Thread(target=heartbeat,daemon=True).start()
import tempfile,shutil,base64,cv2,zipfile
p=subprocess.Popen(["gz","sim","-s","-r","motion.sdf"],stdout=open("motion.log","w"),stderr=subprocess.STDOUT,start_new_session=True)
try:
 import tempfile,shutil,base64,cv2
 cv2.setNumThreads(1)
 tmp=tempfile.TemporaryDirectory(dir="/dev/shm")
 root=Path(tmp.name)
 for sub in ("scenes","depth","lidar",*views):(root/sub).mkdir(exist_ok=True)
 frames=[]
 truth={}
 for j in [bay]:
  for index,sec in enumerate(range(5,45),-5):
   t,acquired,bound=events.get(timeout=40)
   assert t==sec*100000000
   began=time.monotonic_ns()
   v=pack[j,t]
   im,d,s=v["image"],v["depth_image"],v["scan"]
   assert stamp(im)==stamp(d)==stamp(s)==t
   stem=hashlib.sha256(f"online-{j}-{index}".encode()).hexdigest()[:12]
   rgb=root/"scenes"/(stem+".png")
   depth=root/"depth"/(stem+".npy")
   scan=root/"lidar"/(stem+".npz")
   npy,npz=io.BytesIO(),io.BytesIO()
   png,ready=encoded.pop((j,t)).result(timeout=2)
   z=np.frombuffer(d.data,dtype="<f4").reshape(height,width)
   np.save(npy,z)
   ranges=np.asarray(s.ranges,np.float32)
   angles=s.angle_min+np.arange(len(ranges))*s.angle_step
   np.savez(npz,ranges=ranges,angles=angles)
   blobs={path.relative_to(root):buf.getvalue() for path,buf in zip((rgb,depth,scan),(png,npy,npz))}
   pending.update(blobs)
   frames.append(dict(stem=stem,sequence=f"s{j}",index=index,rgb_ns=stamp(im),depth_ns=stamp(d),lidar_ns=stamp(s),sha256={p.name:hashlib.sha256(blob).hexdigest() for p,blob in blobs.items()}))
   f=frames[-1]
   f["bounds"]=bounds[t]
   f["views"]={}
   for name in views:
    m=v[name]
    assert stamp(m)==t and (m.width,m.height,m.step)==(320,192,960)
    f["views"][name]=dict(source_ns=stamp(m),sha256=hashlib.sha256(m.data).hexdigest())
   f["acquired"]=acquired
   f["bound"]=bound
   f["began"]=began
   f["saved"]=time.monotonic_ns()
   obs=observe(Payload(blobs),f,dict(width=width,height=height,fx=width/1.6,fy=width/1.6,cx=width/2,cy=height/2),t,connected_panel=True)
   f["observed"]=time.monotonic_ns()
   if index==-5:print("warm",flush=True)
   if index<0:
    frames.pop()
    continue
   if Path.cwd().parent.name=="quadNsplit4" and index in (7,24):
    tracker.prev=None
    f["injected_track_reset"]=True
   row=tracker.step(f,*obs)
   tracked=time.monotonic_ns()
   payload=base64.b64encode(blobs[rgb.relative_to(root)]).decode("ascii")
   tail=json.dumps([row,payload],allow_nan=False,separators=(",",":"))
   serialized=time.monotonic_ns()
   f["png_ready_ns"]=ready
   f["received_ns"]=received[t]
   f["timing_ms"]=dict(spread=(max(received[t].values())-min(received[t].values()))/1e6,
      queue=(began-acquired)/1e6,encode_hash=(f["saved"]-began)/1e6,
      observe=(f["observed"]-f["saved"])/1e6,tracker=(tracked-f["observed"])/1e6,
      row_and_payload=(serialized-tracked)/1e6)
   print("["+json.dumps(f,allow_nan=False)+","+tail[1:],flush=True)
  # saved is the in-memory snapshot timestamp. Persist after the final send.
  for path,blob in pending.items():
   if (root/path).write_bytes(blob)!=len(blob):raise IOError("short write")
  time.sleep(.1)
  for f in frames:
   t=f["rgb_ns"]
   for name in views:
    (root/name/(f["stem"]+".rgb")).write_bytes(pack[j,t][name].data)
   sec=t//100000000
   rgb=root/"scenes"/(f["stem"]+".png")
   def near(name):
    ps=poses[name].copy()
    u=min(ps,key=lambda x:abs(x-t))
    assert abs(u-t)<15000000
    return dict(source_ns=u,xyz=ps[u][0],q_xyzw=ps[u][1])
   rig=near(f"rig{j}")
   crossing=near("item1") if j==1 else None
   present=j in (2,3) or j==1 and abs(crossing["xyz"][1]-18)<.86
   slot=0
   if j==4:
    crossing=[near("item4"),near("itemB4")]
    slot=int(sec>=25)
    present=abs(crossing[slot]["xyz"][1]-72)<=1.0
   kind,color,label=cases[j][slot] if present else (None,None,None)
   truth[rgb.name]=dict(target=dict(identity=f"online-bay{j}-item{slot}" if present else None,object_class=kind,color=color,id=label),present=present,rig=rig,crossing=crossing)

 (root/"truth.json").write_text(json.dumps(truth))
finally:
 encoder.shutdown(wait=True)
 if p.poll() is None:
  os.killpg(p.pid,signal.SIGINT)
  try:p.wait(5)
  except subprocess.TimeoutExpired:
   p.terminate()
   try:p.wait(3)
   except subprocess.TimeoutExpired:
    # Only the exact isolated simulator child. Captures are already in tmp.
    p.kill()
    p.wait(5)
 (root/"shutdown.json").write_text(json.dumps(dict(returncode=p.returncode)))

shutil.copytree(root,"..",dirs_exist_ok=True)
tmp.cleanup()
