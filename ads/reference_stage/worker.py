"""Isolated OpenGL process. Read a server-compiled plan and emit only silent MP4 files."""

import sys
import json
import subprocess
from pathlib import Path
from math import tan, radians, cos, sin
import numpy as np

if __name__ != "__main__":
    raise ImportError("Start this worker through ads.reference3d")
root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "vendor" / "tidegl313"), str(root / "ads")]
import moderngl as gl
from reference_stage.geometry import unit, Geo, Z, I
from reference_stage.scene import Scene, wheel, traj

plan = json.load(sys.stdin)
ctx = gl.create_standalone_context()
scene = Scene(plan)
W, H = plan["width"] * 2, plan["height"] * 2
flat = ctx.texture((W, H), 4)
depth = ctx.depth_texture((W, H))
depth.compare_func = ""
fb = ctx.framebuffer([flat], depth)
res = ctx.simple_framebuffer((W, H), components=3)
vert = """#version 330
in vec3 pos; in vec3 tint;
uniform mat4 vp;uniform mat4 local;
out vec3 c;out vec3 w;
void main(){c=tint; w=(local*vec4(pos,1)).xyz;gl_Position=vp*vec4(w,1);}"""
frag = """#version 330
in vec3 c;in vec3 w;out vec4 outColor;
uniform vec3 eye;uniform vec3 vehicle;uniform vec3 heading;uniform int id;
float hash(vec2 p){return fract(sin(dot(p,vec2(13.71,76.94)))*43758.5453);}
void main(){
 vec3 n=normalize(cross(dFdx(w),dFdy(w)));
 vec3 sun=normalize(vec3(.44,.8,.46));
 float dist=length(eye-w);
 float s=w.x*.19+w.y*.51+w.z*.6;
 float mask=sin(s)+.45*sin(s*3.+.16*w.x)+.31*cos(w.y*1.6)+.14*sin(w.x*4.+w.y*6.);
 float light=smoothstep(-.4,.09,mask);
 vec3 col=c;
 float d=dot(sun,n);
 if(id==0){
   col*=mix(vec3(.61,.67,.91),vec3(1.33,1.14,.91),light);
   if(abs(n.z)>.94 && c.b>.32 && c.r<.36){
     col+=vec3(.11,.053,.015)*light+.044*(hash(floor(w.xy*27.))-.5);
   }
   vec3 q=w-vehicle;
   vec2 offset=vec2(dot(q,heading),dot(q,vec3(-heading.y,heading.x,0)));
   float ao=1.-smoothstep(.88,1.05,length(max(abs(offset/vec2(2.42,1.12))-vec2(.61,.5),0.)/vec2(.39,.5)));
   vec2 a=offset-vec2(dot(-sun,heading),dot(-sun,vec3(-heading.y,heading.x,0)))*1.24;
   float cast=(1.-smoothstep(.93,1.02,length(a/vec2(2.85,1.53))))*light;
   if(abs(q.z)<.1)col*=1.-.55*ao-.31*cast;
   if(abs(n.z)<.85)col*=.9+.3*max(d,0.);
 } else if(id==1){
   float glow=step(.24,d);
   col*=mix(vec3(.74,.79,.96),vec3(1.13,1.03,.96),glow);
   col*=mix(vec3(.83,.88,1.),vec3(1.16,1.04,.89),light);
   if(c.r>.5&&c.g>.46)col+=vec3(.31,.18,.07)*smoothstep(.93,.98,dot(reflect(normalize(w-eye),n),sun));
   if(c.b>.28&&c.r<.27)col+=vec3(.065,.085,.12)*step(.15,sin(w.x*.9+w.y*1.2+w.z*2.));
   if(c.r>.8&&c.g<.35)col.r=1.;
 } else if(id==2) col*=vec3(.74,.83,.97)+vec3(.38,.17,.04)*light;
 else if(id==3)col*=.59+.24*light;
 float haze=1.-exp(-.009*max(0.,dist-13.));
 col=mix(col,vec3(.63,.53,.61),haze);
 outColor=vec4(col,1.);
}"""
prog = ctx.program(vertex_shader=vert, fragment_shader=frag)
quad = """#version 330
out vec2 uv;
void main(){vec2 a=vec2((gl_VertexID<<1)&2,gl_VertexID&2);uv=a;gl_Position=vec4(a*2.-1.,0.,1.);}"""
post = ctx.program(
    vertex_shader=quad,
    fragment_shader="""#version 330
in vec2 uv;out vec4 o;uniform sampler2D col;uniform sampler2D dep;uniform mat4 inv;uniform vec3 eye;
float at(vec2 p){return .045/max(.000001,1.-texture(dep,p).r);}
void main(){
 vec3 a=texture(col,uv).rgb;vec2 e=1./vec2(textureSize(col,0));float z=at(uv);
 vec4 b=inv*vec4(uv*2.-1.,1.,1.);vec3 dir=normalize(b.xyz/b.w-eye);
 float heading=atan(dir.x,dir.y);float h=dir.z;
 vec3 sky=mix(vec3(1.,.648,.38),vec3(.34,.44,.69),smoothstep(.075,.56,h));
 for(int i=1;i<=4;i++){
 float k=float(i);
 float edge=.19-.046*k+.065*sin(heading*7.+k)+.036*sin(heading*16.+k*3.)+.018*cos(heading*52.+k)+.006*sin(heading*100.);
 if(h<edge) sky=mix(vec3(.81,.52,.52),vec3(.175,.245,.35),k*.219);
 }
 float sun=length(dir-normalize(vec3(.44,.8,.27)));
 if(sun<.035)sky=vec3(1.,.96,.68);
 if(z>900.)a=sky;
 else {
 float jump=max(abs(z-at(uv+vec2(e.x,0.))),abs(z-at(uv+vec2(0.,e.y))));
 a=mix(a,vec3(.055,.058,.103),.59*smoothstep(.04,.115,jump/z));
 }
 a+=vec3(.215,.12,.038)*exp(-sun*4.)*smoothstep(.3,8.,z);
 a*=1.025-.20*dot(uv-.5,uv-.5);
 o=vec4(a,1.);
}""",
)
canvas = ctx.vertex_array(post, [])
mist = ctx.program(
    vertex_shader="""#version 330
in vec3 pos;in vec3 fade;out vec3 v;uniform mat4 vp;
void main(){v=fade;gl_Position=vp*vec4(pos,1.);}""",
    fragment_shader="""#version 330
in vec3 v;out vec4 o;
void main(){float r=dot(v.xy,v.xy);o=vec4(1.,.945,1.,v.z*(1.-smoothstep(.1,1.,r)));}""",
)


def mat(prog, key, m):
    prog[key].write(m.T.astype("f4").tobytes())


def make(g):
    buf = ctx.buffer(g.mesh().tobytes())
    return ctx.vertex_array(prog, [(buf, "3f 3f", "pos", "tint")]), buf


meshes = {k: make(g) for k, g in scene.meshes.items()}


def skid(t):
    g = Geo()
    for i in [2, 3]:
        prev = None
        for f in range(178, min(int(t * 24) + 1, 345)):
            m = wheel(f / 24, i, True)
            u = m[:3, 3] - 0.297 * Z
            pair = [u + v * m[:3, 1] for v in [-0.093, 0.093]]
            if prev:
                g.q(prev[0], prev[1], pair[1], pair[0], "39394a")
            prev = pair
    return g


def draw(n):
    t = scene.track[n]
    shot = next(view for view in scene.views if view["end"] > n)
    cabin = shot["view"] == "cockpit"
    eye, target, fov = scene.camera(n, shot)
    forward = unit(target - eye)
    right = unit(np.cross(forward, Z))
    up = np.cross(right, forward)
    view = I.copy()
    view[:3, :3] = np.array([right, up, -forward])
    view[:3, 3] = -view[:3, :3] @ eye
    a = 1 / tan(radians(fov * 0.5))
    near = 0.045
    far = 430.0
    proj = np.array(
        [
            [a, 0, 0, 0],
            [0, a * W / H, 0, 0],
            [0, 0, -(near + far) / (far - near), -2 * near * far / (far - near)],
            [0, 0, -1, 0],
        ]
    )
    vp = proj @ view
    poses0 = scene.matrices(n)
    fb.use()
    ctx.enable(gl.DEPTH_TEST)
    ctx.disable(gl.BLEND)
    fb.clear(0, 0, 0, 1, depth=1)
    mat(prog, "vp", vp)
    prog["eye"].value = tuple(eye)
    prog["vehicle"].value = tuple(poses0["Pearl"][:3, 3])
    prog["heading"].value = tuple(poses0["Pearl"][:3, 0])
    for name, (vao, _) in meshes.items():
        if name != "Pass" and (name in ("Cabin", "Steering")) != cabin:
            continue
        mat(prog, "local", poses0[name])
        prog["id"].value = 0 if name == "Pass" else (2 if cabin else 1)
        vao.render()
    if scene.slide and 7.5 < t < 16:
        mk = skid(t)
        obj, buffer = make(mk)
        prog["id"].value = 3
        mat(prog, "local", I)
        obj.render()
        obj.release()
        buffer.release()
        clouds = []
        ctx.enable(gl.BLEND)
        ctx.blend_func = gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA
        fb.depth_mask = False
        for f in range(max(179, int((t - 1.6) * 24)), min(344, int(t * 24))):
            age = t - f / 24
            sl = traj(f / 24, True)[5]
            _, _, fw, lf, *_ = traj(f / 24, True)
            for i in (2, 3):
                p = (
                    wheel(f / 24, i, True)[:3, 3]
                    + Z * (0.89 * age + 0.04)
                    + fw * (age * 2.1 - 0.27)
                    + lf * (age * (0.8 + 1.5 * cos(4 * f + i)))
                )
                size = 0.43 + age * (1.73 + 0.18 * sin(2 * f))
                alpha = 0.84 * sl * (1 - age / 1.61)
                for x, y in [(-1, -1), (1, -1), (1, 1), (-1, -1), (1, 1), (-1, 1)]:
                    clouds.append(
                        (*(p + size * (x * right + y * 0.75 * up)), x, y, alpha)
                    )
        if clouds:
            buf = ctx.buffer(np.array(clouds, "f4").tobytes())
            vao = ctx.vertex_array(mist, [(buf, "3f 3f", "pos", "fade")])
            mat(mist, "vp", vp)
            vao.render()
            vao.release()
            buf.release()
        fb.depth_mask = True
        ctx.disable(gl.BLEND)
    res.use()
    ctx.disable(gl.DEPTH_TEST)
    flat.use(0)
    depth.use(1)
    post["col"] = 0
    post["dep"] = 1
    post["eye"].value = tuple(eye)
    mat(post, "inv", np.linalg.inv(vp))
    canvas.render(vertices=3)
    return res.read(components=3, alignment=1)


# Each displayed frame comes from the same world clock. Only the VAE input
# repeats the final frame to fill the temporal grid.
filters = (
    "vflip," + ("hflip," if plan["mirror"] else "") + "scale=iw/2:ih/2:flags=lanczos"
)
cmd = [
    sys.argv[1],
    "-v",
    "error",
    "-nostdin",
    "-f",
    "rawvideo",
    "-pix_fmt",
    "rgb24",
    "-s",
    f"{W}x{H}",
    "-r",
    "24",
    "-i",
    "-",
]
enc = [
    "-c:v",
    "libx264",
    "-preset",
    "veryfast",
    "-crf",
    "12",
    "-pix_fmt",
    "yuv420p",
    "-movflags",
    "+faststart",
    "-an",
]
with subprocess.Popen(
    cmd + ["-vf", filters] + enc + ["preview.mp4"], stdin=subprocess.PIPE
) as writer:
    for frame in range(plan["displayed"]):
        writer.stdin.write(draw(frame))
if writer.returncode:
    raise RuntimeError("3D video encoding failed")
pad = plan["frames"] - plan["displayed"]
subprocess.run(
    [
        sys.argv[1],
        "-v",
        "error",
        "-nostdin",
        "-i",
        "preview.mp4",
        "-vf",
        f"tpad=stop_mode=clone:stop={pad}",
    ]
    + enc
    + ["input.mp4"],
    check=True,
)
