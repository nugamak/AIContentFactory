import * as T from 'three'
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js'
import { follow } from "./motion.mjs"

function make(parent,node,x=0,y=0,z=0){parent.add(node);node.position.set(x,y,z);return node}
function ball(group,m,x,y,z,w,h=w,d=w){
 const g=make(group,new T.Mesh(new T.SphereGeometry(1,24,16),m),x,y,z)
 g.scale.set(w,h,d);return g
}
function box(group,m,x,y,z,w,h,d,r=.05){
 return make(group,new T.Mesh(new RoundedBoxGeometry(w,h,d,w>1?6:1,r),m),x,y,z)
}
function hoop(group,m,x,y,z,r,thick=.03){
 return make(group,new T.Mesh(new T.TorusGeometry(r,thick,6,36),m),x,y,z)
}
const flat=color=>new T.MeshBasicMaterial({color})
// Generated studio reflections in normal space. No external textures or HDRI.
function mat(kind){
 const b=document.createElement('canvas');b.width=b.height=256
 const g=b.getContext('2d'),r=g.createLinearGradient(64,0,180,254)
 const shades={
  body:['#626c81','#b7c3d6','#616a7c','#2b3240','#252a36','#151823','#454c59','#191c24'],
  chrome:['#535865','#f7f8ff','#b1bbc9','#343541','#171924','#6e6f79','#d4cdd1','#23242b'],
  visor:['#515665','#2d3542','#181a22','#0a0c11','#04050a','#070917','#11131b','#282533'],
  copper:['#ec6337','#ffeadc','#ff9559','#ff5800','#b2370d','#602310','#ff7731','#481913']
 }[kind]
 ;[0,.13,.24,.455,.472,.65,.85,1].forEach((x,i)=>r.addColorStop(x,shades[i]))
 g.fillStyle=r;g.fillRect(0,0,256,256)
 for(const [x,y,a,l,angle,color] of [[85,48,57,6,-.46,'#ffffffaa'],[172,56,28,3,.54,'#ffffff69'],[227,100,6,40,-.22,'#ffb99891'],[30,164,5,39,-.43,'#ffd3bf80']]){
  g.globalAlpha=kind==='body'?.42:kind==='visor'?.59:1;g.fillStyle=color;g.beginPath();g.ellipse(x,y,a,l,angle,0,Math.PI*2);g.fill()
 }
 g.globalAlpha=1
 const grad=g.createRadialGradient(128,128,95,128,128,128)
 grad.addColorStop(0,'#00000000');grad.addColorStop(.83,'#14162150');grad.addColorStop(1,kind==='visor'?'#9a735e':'#ffaf72')
 g.fillStyle=grad;g.fillRect(0,0,256,256)
 const tex=new T.CanvasTexture(b);tex.colorSpace=T.SRGBColorSpace
 return new T.MeshMatcapMaterial({matcap:tex})
}

// The same inline KadrDeck artwork as the SVG button, projected onto the shell.
function badge(parent, mark, y, z, width, tilt) {
 const canvas=document.createElement("canvas")
 canvas.width=160;canvas.height=112
 canvas.getContext("2d").drawImage(mark,0,0,160,112)
 const map=new T.CanvasTexture(canvas)
 map.colorSpace=T.SRGBColorSpace
 const plate=make(parent,new T.Mesh(new T.PlaneGeometry(width,width*.704),
   new T.MeshBasicMaterial({map,transparent:true,depthWrite:false})),0,y,z)
 plate.rotation.set(-tilt,z<0?Math.PI:0,0)
}

function makeArm(body,side,{shell,metal,rubber,trim,glass}) {
 const joint=make(body,new T.Group(),side*1.28,-.04,0)
 box(joint,metal,-side*.145,0,0,.39,.175,.2)
 ball(joint,shell,0,0,0,.223,.234,.236)
 for(const face of [-1,1]){
   hoop(joint,trim,0,0,face*.209,.106,.019)
   ball(joint,glass,0,0,face*.219,.089,.092,.032)
 }
 const shoulder=make(joint,new T.Group())
 shoulder.rotation.order="ZXY"
 box(shoulder,metal,0,-.196,0,.133,.3,.142)
 const elbow=make(shoulder,new T.Group(),0,-.329,0)
 ball(elbow,rubber,0,0,0,.115)
 box(elbow,shell,0,-.114,0,.245,.21,.23,.08)
 box(elbow,metal,0,-.211,0,.217,.061,.2,.03)
 const wrist=make(elbow,new T.Group(),0,-.276,0)
 ball(wrist,rubber,0,0,0,.085)
 box(wrist,shell,0,-.119,0,.35,.204,.238,.084)
 box(wrist,trim,0,-.122,.113,.163,.025,.02,.009)
 box(wrist,rubber,0,-.12,-.115,.19,.09,.024,.021)
 const fingers=[]
 for(const digit of [-1,0,1]){
   const knuckle=make(wrist,new T.Group(),digit*.104,-.209,0)
   fingers.push(knuckle)
   box(knuckle,metal,0,-.046,0,.078,.115,.096,.033)
   const tip=box(knuckle,metal,0,digit?-.135:-.16,-.026,.071,digit?.078:.123,.083,.032)
   tip.rotation.x=.45
   knuckle.rotation.z=digit*.075
 }
 const thumb=box(wrist,metal,-side*.194,-.167,-.04,.086,.165,.111,.04)
 thumb.rotation.z=-side*.43
 // Aim in body space. Convert back to parent space so lifting the shoulder
 // doesn't also rotate the palm through the face.
 const forearm=new T.Euler(0,0,0,"ZXY"), palm=forearm.clone()
 const aimQ=new T.Quaternion(), inverse=new T.Quaternion()
 // Each rigid part inherits its parent's pivot and retains its local dimensions.
 return (p,dt)=>{
   const wave=side<0?p.wave:0, point=side===p.side?p.point:0
   const aim=Math.max(0,side*p.x)
   shoulder.rotation.z=follow(shoulder.rotation.z,side*(.35+1.65*wave+.15*aim+.47*point),dt,12)
   shoulder.rotation.x=follow(shoulder.rotation.x,-.14-wave*.42-point*.65,dt,10)
   forearm.x=follow(forearm.x,-.51-2.27*wave-1.11*point,dt,14)
   forearm.z=follow(forearm.z,side*(.07+.18*point),dt,14)
   palm.x=follow(palm.x,-.33-2.75*wave-1.62*point+.57*p.press*point,dt,17)
   palm.z=follow(palm.z,side*(-.08+p.wrist*wave*.54),dt,21)
   aimQ.setFromEuler(forearm)
   elbow.quaternion.multiplyQuaternions(inverse.copy(shoulder.quaternion).invert(),aimQ)
   wrist.quaternion.setFromEuler(palm).premultiply(inverse.copy(aimQ).invert())
   fingers.forEach((f,i)=>{
     f.rotation.x=follow(f.rotation.x,.31*(1-wave)+(i===1?-.3:1.04)*point,dt,19)
   })
 }
}

function drawBot(root,camera,mark) {
 const shell=mat("body"), metal=mat("chrome"), glass=mat("visor"), trim=mat("copper")
 const rubber=flat("#0b0d13"), light=flat("#ff5800"), led=flat("#ffb281")
 const body=make(root,new T.Group()), head=make(body,new T.Group())
 camera.position.set(0,.1,8.6);camera.lookAt(0,0,0)
 const skin=ball(head,shell,0,.03,0,1.19,1.06,1)
 skin.geometry.dispose()
 skin.geometry=new T.SphereGeometry(1,56,36)
 box(head,metal,0,.004,.699,1.99,.972,.81,.39)
 box(head,rubber,0,0,.73,1.932,.916,.793,.378)
 box(head,glass,0,0,.766,1.902,.885,.77,.367)
 box(head,trim,0,-.576,.858,.32,.034,.04,.016)
 badge(head,mark,.685,.806,.344,.66)
 // Recessed rear service plate, exhaust slots and a second attached KD insignia.
 const rear=make(head,new T.Group(),0,.01,-.84)
 ball(rear,rubber,0,0,0,.701,.676,.192)
 ball(rear,metal,0,0,-.024,.662,.646,.182)
 ball(rear,shell,0,0,-.04,.647,.634,.19)
 badge(rear,mark,.09,-.235,.56,0)
 for(let i=0;i<3;i++) {
   const vent=box(rear,rubber,0,-.187-i*.075,-.224+i*.009,.605-i*.105,.042,.016,.008)
   vent.rotation.x=.18
 }
 for(const sign of [-1,1]){
   const band=hoop(head,metal,0,.026,-.278,1.023,.009)
   band.scale.x=1.134
   band.position.z-=sign*.026
 }
 const eyes=[-1,1].map(s=>{
   const eye=make(head,new T.Group(),s*.343,-.035,1.168)
   ball(eye,light,0,0,0,.081,.176,.027)
   ball(eye,led,-.008,.04,.02,.027,.093,.009)
   return eye
 })
 const arms=[-1,1].map(s=>makeArm(body,s,{shell,metal,rubber,trim,glass}))
 return (p,dt,angle)=>{
   body.position.y=p.lift
   body.rotation.y=angle+follow(body.rotation.y-angle,p.turn+p.x*.082,dt,9)
   head.rotation.y=follow(head.rotation.y,p.x*.23,dt,14)
   head.rotation.x=follow(head.rotation.x,p.y*.16+p.nod,dt,16)
   head.rotation.z=follow(head.rotation.z,p.tilt-p.x*.036,dt,13)
   eyes.forEach((eye,i)=>{
     eye.position.x=follow(eye.position.x,(i?1:-1)*.343+p.x*.086,dt,35)
     eye.position.y=follow(eye.position.y,-.035-p.y*.062,dt,35)
     eye.scale.y=i?p.right:p.left
   })
   for(const arm of arms)arm(p,dt)
 }
}

export function createModel(canvas,mark,showcase) {
 const renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:true,powerPreference:"low-power"})
 const root=new T.Scene(),camera=new T.PerspectiveCamera(19.2,300/210,.1,50)
 function release(){
   canvas.removeAttribute("data-ready")
   const assets=new Set()
   root.traverse(({material,geometry})=>{
     if(material)for(const item of [geometry,material,material.map,material.matcap])if(item)assets.add(item)
   })
   for(const item of assets)item.dispose()
   renderer.dispose()
   if(!renderer.getContext().isContextLost())renderer.forceContextLoss()
 }
 try{
   const draw=drawBot(root,camera,mark)
   return {
     release,
     resize(width){
       const w=Math.min(showcase?960:480,Math.ceil(width*Math.min(devicePixelRatio,showcase?2:1.5)))
       renderer.setSize(w,Math.round(w*.7),false)
     },
     paint(p,dt,angle){
       draw(p,dt,angle)
       renderer.render(root,camera)
       const {render,memory}=renderer.info
       if(render.frame===1){
         if(!renderer.getContext().isContextLost())canvas.setAttribute("data-ready","")
         canvas.dataset.stats=JSON.stringify({calls:render.calls,triangles:render.triangles,...memory})
       }
       canvas.dataset.frames=String(render.frame)
     },
   }
 }catch(error){release();throw error}
}
