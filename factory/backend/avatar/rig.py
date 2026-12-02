"""Original procedural Mira rig, rendered as shaded 3D ellipsoid surfaces."""
import numpy as np

class Scene:
    def __init__(self, width: int, height: int):
        self.width, self.height, self.scale = width, height, width / 2.5
        self.x = (np.arange(self.width, dtype="float32") - self.width/2)/self.scale
        self.y = 2.46 - np.arange(self.height, dtype="float32")/self.scale
        x,y = self.x[None,:],self.y[:,None]
        background = np.exp(-((x+.4)**2/1.5+(y-.7)**2/2.8))
        ring = .09*np.exp(-((np.sqrt((x-.06)**2+(y-.52)**2)-.96)/.013)**2)
        vignette = np.clip(1-.15*x**2-.045*y**2,.3,1)
        self.rgb = ((np.array([12,18,23])+background[:,:,None]*[17,24,28]+ring[:,:,None]*[36,87,83])*vignette[:,:,None]).astype("uint8")
        self.z = np.full((self.height,self.width),-10,dtype="float32")

    def ellipsoid(self, centre, radii, rgb, turn=0, metallic=0.0):
        cx,cy,cz = centre
        rx,ry,rz = radii
        cs,sn=np.cos(turn),np.sin(turn)
        bx = float(np.hypot(cs*rx,sn*ry))
        by = float(np.hypot(sn*rx,cs*ry))
        x0=min(self.width,max(0,int((cx-bx)*self.scale+self.width/2)-1))
        x1=min(self.width,max(0,int((cx+bx)*self.scale+self.width/2)+2))
        y0=min(self.height,max(0,int((2.46-cy-by)*self.scale)-1))
        y1=min(self.height,max(0,int((2.46-cy+by)*self.scale)+2))
        x,y = self.x[None,x0:x1]-cx,self.y[y0:y1,None]-cy
        u,v=(cs*x+sn*y)/rx,(-sn*x+cs*y)/ry
        radius=u*u+v*v
        w=np.sqrt(np.maximum(0,1-radius))
        depth=cz+rz*w
        old=self.z[y0:y1,x0:x1]
        mask=(radius <= 1)&(depth>old)
        if not mask.any():
            return
        a,b,c=u[mask]/rx,v[mask]/ry,w[mask]/rz
        nx,ny,nz=cs*a-sn*b,sn*a+cs*b,c
        inv=1/np.maximum(np.sqrt(nx*nx+ny*ny+nz*nz),1e-5)
        nx,ny,nz=nx*inv,ny*inv,nz*inv
        key=np.maximum(0,-.52*nx+.61*ny+.60*nz)
        fill=np.maximum(0,.69*nx+.12*ny+.71*nz)
        rim=np.maximum(0,.73*nx+.66*ny-.15*nz)
        glint=np.maximum(0,-.30*nx+.36*ny+.88*nz)**(18 if metallic else 36)
        factor=.46 + .47*key + .14*fill
        colours=np.asarray(rgb)[None,:]*factor[:,None]+rim[:,None]*[6,21,21]+glint[:,None]*([55,66,74] if metallic else [13,10,8])
        self.rgb[y0:y1,x0:x1][mask]=np.clip(colours,0,255).astype("uint8")
        old[mask]=depth[mask]


def static_scene(scene):
    draw=scene.ellipsoid
    ink=(31,44,55)
    copper=(182,117,80)
    draw((0,-1.30,-.20),(1.15,.42,.4),ink)
    draw((-.49,-1.20,-.11),(.65,.35,.34),(40,53,64),.25)
    draw((.53,-1.22,-.11),(.63,.35,.33),(36,48,57),-.23)
    draw((.00,-.98,.16),(.38,.20,.26),(26,38,47))
    draw((.01,-.65,.16),(.24,.57,.30),(161,100,69),-.08)
    draw((-.13,-1.06,.40),(.18,.035,.025),(90,157,150),-.35,1)
    draw((.12,-1.10,.40),(.16,.033,.026),(63,124,122),.46,1)

    draw((-.03,.46,-.20),(.75,.92,.57),(30,45,50),.06)
    draw((-.57,.25,-.11),(.25,.68,.39),(25,49,50),-.13)
    draw((.55,.29,-.10),(.26,.64,.36),(23,49,51),.20)
    draw((-.61,.25,.13),(.14,.20,.17),copper,-.14)
    draw((.62,.26,.13),(.13,.21,.17),copper,.14)
    draw((-.65,.24,.28),(.063,.093,.027),(138,78,59),-.10)
    draw((.66,.25,.29),(.061,.098,.030),(142,78,58),.13)
    draw((-.69,.091,.31),(.039,.042,.035),(124,195,166),0,1)
    draw((-.689,.023,.34),(.023,.037,.023),(72,136,135),0,1)
    draw((.687,.111,.32),(.027,.036,.027),(144,189,164),0,1)

    draw((-.012,.40,.055),(.617,.79,.565),(203,130,92),.02)
    draw((-.27,.24,.31),(.272,.29,.269),(204,126,91),.22)
    draw((.25,.25,.304),(.281,.29,.272),(194,117,84),-.19)
    draw((-.023,-.163,.262),(.369,.238,.287),(190,116,82),.02)
    draw((-.016,.356,.55),(.072,.208,.104),(211,140,100),-.06)
    draw((-.014,.194,.60),(.103,.078,.115),(209,131,94),.045)
    draw((-.073,.166,.630),(.025,.018,.022),(118,62,54),-.12)
    draw((.046,.164,.627),(.022,.016,.018),(120,63,54),.10)

    hair=((29,55,57),(34,67,65),(32,62,62),(42,77,71),(39,69,67),(31,58,60))
    for k,(x,y,ang) in enumerate([(-.43,.94,-.46),(-.28,1.08,-.42),(-.09,1.17,-.28),(.16,1.18,.06),(.37,1.09,.53),(.48,.95,.77)]):
        draw((x,y,.33+k*.008),(.145,.26,.245),hair[k],ang)
    draw((-.44,.94,.41),(.31,.14,.196),(35,67,64),.42)
    draw((-.20,1.092,.43),(.36,.15,.191),(40,72,67),.36)
    draw((.101,1.174,.40),(.32,.147,.194),(44,75,70),.08)
    draw((.44,1.043,.39),(.26,.127,.188),(34,66,66),-.54)
    draw((-.543,.817,.40),(.181,.097,.174),(37,70,65),.74)
    draw((-.525,.880,.520),(.165,.033,.056),(58,93,82),.73)
    draw((.342,1.106,.544),(.161,.036,.038),(54,92,81),-.49)
    for x,y,z in [(-.382,.306,.548),(-.359,.284,.56),(-.338,.314,.56),(-.315,.291,.57),(.351,.30,.553),(.386,.27,.540)]:
        draw((x,y,z),(.011,.009,.012),(134,78,59))
    draw((.365,.218,.534),(.019,.011,.022),(111,64,52))


def animated_face(scene, w):
    draw=scene.ellipsoid
    for side,x,lr in [(-1,-.237,"Left"),(1,.234,"Right")]:
        blink=w["eyeBlink"+lr]
        wide=w["eyeWide"+lr]
        tilt=-side*.099
        v=max(.019,.056+.013*wide-.045*blink)
        draw((x,.474,.49),(.162,.073,.092),(126,74,57),tilt)
        draw((x,.476,.538),(.149,v,.083),(226,214,199),tilt)
        eye_y=.478+.008*wide-.017*blink
        if blink<.70:
            draw((x-.015,eye_y,.604),(.054,min(.055,v*.94),.036),(52,101,83),0,1)
            draw((x-.016,eye_y,.634),(.027,min(.034,v*.76),.016),(12,23,30),0,1)
            draw((x-.031,eye_y+.014,.648),(.011,.009,.008),(241,246,236),0,1)
        draw((x,.478+v*.80,.60),(.150,.012,.031),(69,49,47),tilt)
        brow_y=.622+.047*w["browOuterUp"+lr]+.032*w["browInnerUp"]-.04*w["browDown"+lr]
        draw((x-side*.002,brow_y,.537),(.168,.025,.054),(60,46,43),-side*.16)
    jaw=w["jawOpen"]
    close=w["mouthClose"]
    funnel=w["mouthFunnel"]
    pucker=w["mouthPucker"]
    smile=(w["mouthSmileLeft"]+w["mouthSmileRight"])*.5
    stretch=(w["mouthStretchLeft"]+w["mouthStretchRight"])*.5
    lower=(w["mouthLowerDownLeft"]+w["mouthLowerDownRight"])*.5
    upper=(w["mouthUpperUpLeft"]+w["mouthUpperUpRight"])*.5
    width=max(.106,.195+.038*stretch+.020*smile-.048*pucker-.026*funnel)
    gape=max(.005,.007+.142*jaw+.037*lower+.013*funnel-.038*close)
    cy=.014-.44*gape+.022*smile
    draw((.00,-.170-.054*jaw,.275),(.33,.216,.278),(195,120,88))
    draw((-.005,cy,.532), (width+.025,gape+.045,.082),(126,67,62))
    draw((-.005,cy,.588), (width,gape,.049),(54,29,39))
    if gape>.032:
        draw((-.004,cy+gape*.44,.621),(width*.69,min(.018,gape*.19),.021),(227,209,187))
    if gape>.069:
        draw((.001,cy-gape*.49,.613),(width*.44,min(.018,gape*.22),.018),(148,65,66))
    draw((-.004,cy+gape+.008*upper,.593),(width+.018,.025+.016*pucker,.064),(155,77,73))
    draw((-.004,cy-gape-.008,.596),(width+.007,.026+.010*jaw,.060),(183,94,83))
    for side,lr in [(-1,"Left"),(1,"Right")]:
        draw((side*width,cy+.031*w["mouthSmile"+lr],.582),(.033,.016,.029),(143,71,65),side*.245)
    return gape
