import os,math,sys,hashlib,json,threading,subprocess,signal,time
from pathlib import Path
from PIL import Image,ImageFont
from gz.transport13 import Node
from gz.msgs10.image_pb2 import Image as Msg
from xml.etree import ElementTree as ET
import itertools
os.environ.update(GZ_PARTITION="rbw_vision_motion_819",LIBGL_ALWAYS_SOFTWARE="1",GALLIUM_DRIVER="llvmpipe",LP_NUM_THREADS="6")
if Path("../truth.json").exists() or any(Path("../scenes").glob("*.png")):
 raise SystemExit("Frozen set exists. Repeat in a fresh sibling layout with empty scenes/ and sim/ directories.")
Path("../scenes").mkdir(exist_ok=True)
src=next((Path.home()/"rbot-guarded/src").rglob("small_warehouse.sdf"))
tree=ET.parse(src)
world=tree.find("world")
for m in world.findall("model"):
 if m.get("name")!="ground_plane":world.remove(m)
for light in world.findall("light"):light.find("cast_shadows").text="false"
world.find("physics/real_time_factor").text=".30"
cases=[[],[("unknown obstruction","orange",None)],[("box","brown","PN47")],[("crate","blue","KD63")]]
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
  for n in range(5):
   for h in range(2):
    color=[".56 .32 .14",".25 .35 .46",".68 .55 .38"][(n+h+sign)%3]
    box(2.6+n*1.05,sign*2.89,.65+h*1.08,.84,.74,.74,color)
    box(2.17+n*1.05,sign*2.89,.65+h*1.08,.03,.09,.74,".75 .65 .48")
  box(3.1,sign*1.62,.39,.84,.65,.78,".57 .39 .22")
  box(3.1,sign*1.62,.8,.9,.72,.06,dark)
 static=parts
 parts=[]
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
 def model(name,visuals,x,l,speed=None,extras=""):
  plugin="" if speed is None else f"""<plugin filename="gz-sim-velocity-control-system" name="gz::sim::systems::VelocityControl"><initial_linear>{speed} 0</initial_linear></plugin>"""
  world.append(ET.fromstring(f"""<model name="{name}{j}"><static>{str(speed is None).lower()}</static><pose>{x} {y+l} 0 0 0 0</pose><link name="body"><gravity>false</gravity>{"".join(visuals)}{extras}</link>{plugin}</model>"""))
 model("bay",static,0,0)
 if objects:model("item",parts,0,-2.5 if j==1 else 0,"0 1" if j==1 else None)
 common="<pose>0 0 .70 0 0 0</pose><always_on>true</always_on><update_rate>2</update_rate>"
 model("rig",[],-1.25,0,".32 0",f"""<sensor name="rgbd" type="rgbd_camera">{common}<topic>/vm{j}</topic><camera><horizontal_fov>{2*math.atan(.8)}</horizontal_fov><image><width>960</width><height>540</height><format>R8G8B8</format></image><clip><near>.08</near><far>12</far></clip></camera></sensor>
 <sensor name="scan" type="gpu_lidar">{common}<topic>/line{j}</topic><lidar><scan><horizontal><samples>721</samples><resolution>1</resolution><min_angle>-1.57079633</min_angle><max_angle>1.57079633</max_angle></horizontal></scan><range><min>.08</min><max>12</max><resolution>.001</resolution></range></lidar></sensor>""")
tree.write("motion.sdf")
from gz.msgs10.laserscan_pb2 import LaserScan
from gz.msgs10.pose_v_pb2 import Pose_V
import numpy as np
node=Node()
pack={}
poses={}
def stamp(m):return m.header.stamp.sec*10**9+m.header.stamp.nsec
def pose(m):
 for p in m.pose:
  if p.name.startswith(("item","rig")): poses.setdefault(p.name,{})[stamp(m)]=(p.position.x,p.position.y,p.position.z)
node.subscribe(Pose_V,"/world/small_warehouse/dynamic_pose/info",pose)
def cb(j,key):
 def receive(m):
  t=stamp(m)
  if 800000000<t<5100000000:
   pack.setdefault((j,t),{})[key]=m
 return receive
for j in range(4):
 for k in ["image","depth_image"]:node.subscribe(Msg,f"/vm{j}/{k}",cb(j,k))
 node.subscribe(LaserScan,f"/line{j}",cb(j,"scan"))
p=subprocess.Popen(["gz","sim","-s","-r","motion.sdf"],stdout=open("motion.log","w"),stderr=subprocess.STDOUT,start_new_session=True)
try:
 for _ in range(120):
  time.sleep(.5)
  if all(sum(k==j and len(v)==3 for (k,t),v in list(pack.items()))>=7 for j in range(4)):break
finally:
 if p.poll() is None:
  os.killpg(p.pid,signal.SIGINT)
  try:p.wait(12)
  except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGTERM);p.wait(10)
print([(t,list(v)) for (j,t),v in pack.items() if j==0][:10])
print([(k,len(v),next(iter(v.items())),list(v.items())[-1]) for k,v in poses.items()][:6])
for j in range(4):
 print(j,[(t,round(v["scan"].world_pose.position.x,3),round(v["scan"].ranges[360],2)) for (k,t),v in pack.items() if k==j and len(v)==3])
root=Path("..")
for sub in ("scenes","depth","lidar"):(root/sub).mkdir(exist_ok=True)
frames=[]
truth={}
for j in range(4):
 for index,sec in enumerate([1,2,2.5,4]):
  t=int(sec*1e9)
  v=pack[j,t]
  im,d,s=v["image"],v["depth_image"],v["scan"]
  assert stamp(im)==stamp(d)==stamp(s)==t
  stem=hashlib.sha256(f"warehouse-vm-{j}-{index}".encode()).hexdigest()[:12]
  rgb=root/"scenes"/(stem+".png")
  depth=root/"depth"/(stem+".npy")
  scan=root/"lidar"/(stem+".npz")
  Image.frombytes("RGB",(960,540),im.data).save(rgb)
  z=np.frombuffer(d.data,dtype="<f4").reshape(540,960)
  np.save(depth,z)
  ranges=np.asarray(s.ranges,np.float32)
  angles=s.angle_min+np.arange(len(ranges))*s.angle_step
  np.savez(scan,ranges=ranges,angles=angles)
  def near(name):
   ps=poses[name]
   u=min(ps,key=lambda x:abs(x-t))
   assert abs(u-t)<15000000
   return dict(source_ns=u,xyz=ps[u])
  rig=near(f"rig{j}")
  crossing=near("item1") if j==1 else None
  present=j in (2,3) or j==1 and abs(crossing["xyz"][1]-18)<.96
  kind,color,label=cases[j][0] if present else (None,None,None)
  truth[rgb.name]=dict(target=dict(object_class=kind,color=color,id=label),present=present,rig=rig,crossing=crossing)
  frames.append(dict(stem=stem,sequence=f"s{j}",index=index,rgb_ns=stamp(im),depth_ns=stamp(d),lidar_ns=stamp(s),sha256={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (rgb,depth,scan)}))
  print(stem,round(float(z[270,480]),3),round(float(ranges[360]),3),kind)
(root/"truth.json").write_text(json.dumps(dict(images=truth,criterion="Visual volume intersects forward 0.35 to 3.5 m and lateral +/-0.5 m. Pose nearest native dynamic_pose/info in world metres. Crossing item origin offset x=2.4.",repeat="Fresh empty root, copy sim/capture.py then cd sim and source /opt/ros/jazzy/setup.bash and run python3 capture.py with Gazebo Harmonic and rbot-guarded checkout."),indent=2))
(root/"manifest.json").write_text(json.dumps(dict(frames=frames,intrinsics=dict(width=960,height=540,fx=600,fy=600,cx=480,cy=270),axes="co-located level, +X forward +Y left +Z up, z=0.70 m, depth axial metres, angles radians positive left",world_sha256=hashlib.sha256(Path("motion.sdf").read_bytes()).hexdigest()),indent=2))
