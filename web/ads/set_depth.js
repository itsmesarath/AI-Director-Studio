// Relative inverse depth. White is near. Masks share the plate's coordinates across every crop.
export function lightReach(near, lamp, radius, strength) {
  const d = near - lamp;
  // A surface between the lamp and camera occludes faster than the background falls off.
  const range = (d > 0 ? .045 : .095) + radius * (d > 0 ? .22 : .39);
  const x = d / range;
  return 1 - strength * (1 - 1 / (1 + x*x*x*x));
}
export function haze(near, strength) {
  return 1 - strength * (1 - (1-near)**1.4);
}
export function rainReach(near, band, strength) {
  return 1 - strength * Math.min(1, Math.max(0, (near-band+.06)/.12));
}

function surface(w,h) {
  const el=document.createElement("canvas");
  el.width=w; el.height=h;
  return el;
}
export function depthField(image,digest) {
  const w=image.naturalWidth,h=image.naturalHeight, preview=surface(w,h);
  const ctx=preview.getContext("2d");
  ctx.drawImage(image,0,0);
  const bytes=ctx.getImageData(0,0,w,h).data, values=new Float32Array(w*h);
  for (let i=0;i<values.length;i++) values[i]=bytes[4*i]/255;
  const masks=new Map();
  function mask(id,key,fn,dry) {
    if (masks.get(id)?.key===key) return masks.get(id).canvas;
    const canvas=surface(w,h), c=canvas.getContext("2d"), rgba=c.createImageData(w,h);
    for (let i=0;i<values.length;i++) rgba.data[i*4+3]=255*fn(values[i],i);
    c.putImageData(rgba,0,0);
    if (dry?.length) {
      c.globalCompositeOperation="destination-out";
      c.scale(w,h);
      for (const points of dry) {
        c.beginPath();
        for (const p of points) c.lineTo(...p);
        c.closePath(); c.fill();
      }
    }
    masks.set(id,{key,canvas});
    return canvas;
  }
  return {
    preview, digest,
    masks(s,atlas) {
      const strength=s.depth.amount/100, dry=s.depth.dry;
      const cfg=s.depth.surfaces;
      const scene=cfg && atlas?.digest===cfg.digest ? atlas.layers(cfg,s.wind) : null;
      const key=(scene?.key || "flat")+strength;
      const wetKey=key+JSON.stringify(dry);
      return {
        scene,
        light(lamp) {
          const {x,y,radius}=s[lamp];
          const near=values[Math.round(y*(h-1)/100)*w+Math.round(x*(w-1)/100)];
          const source=scene?.kind(Math.round(y*(h-1)/100)*w+Math.round(x*(w-1)/100));
          return mask(lamp,[key,near,radius,source].join(), (n,i)=>{
            const kind=scene?.kind(i);
            const obstruction=kind!==source && (kind==="leaves" || kind==="roof") ? 1-.66*strength : 1;
            return obstruction*lightReach(n,near,radius/100,strength);
          });
        },
        mist:()=>mask("mist",key,(n,i)=>haze(scene?.kind(i)==="sky"?0:n,strength)),
        rain:band=>mask("rain"+band,wetKey,(n,i)=>scene?.dry[i]?0:rainReach(n,band,strength),dry),
        glow:()=>mask("glow",key,(_,i)=>scene.kind(i)==="window" ? .5*strength : 0),
        wet:()=>mask("wet",wetKey,(_,i)=>scene.dry[i]?0:
          (scene.kind(i)==="puddle" ? 1 : scene.kind(i)==="ground" ? .48 : 0)*strength,dry),
        water:()=>mask("water",wetKey,(_,i)=>!scene.dry[i] && scene.kind(i)==="puddle"?strength:0,dry),
      };
    }
  };
}

// A small virtual camera truck over a textured depth mesh. Used for inspection only.
export function depthMesh() {
  const canvas=surface(1,1);
  const gl=canvas.getContext("webgl2",{antialias:true,alpha:false});
  if (!gl) return null;
  const program=gl.createProgram();
  function shader(type,src) {
    const sh=gl.createShader(type);
    gl.shaderSource(sh,"#version 300 es\n"+src); gl.compileShader(sh);
    gl.attachShader(program,sh); gl.deleteShader(sh);
  }
  shader(gl.VERTEX_SHADER,`
    uniform sampler2D depthTex;
    uniform vec2 cells;
    uniform float truck;
    out vec2 uv;
    void main() {
      int id=gl_VertexID/6;
      int corner=gl_VertexID%6;
      vec2 offset=vec2(corner==1||corner==3||corner==5,corner==2||corner==4||corner==5);
      uv=(vec2(id%int(cells.x),id/int(cells.x))+offset)/cells;
      float nearValue=textureLod(depthTex,uv,0.0).r;
      float z=1.0/(0.30+nearValue);
      vec2 world=(uv*2.0-1.0)*vec2(1.0,-1.0)*z;
      world.x-=truck*(1.0-.65*z);
      gl_Position=vec4(world*1.065, z-1.35, z);
    }`);
  shader(gl.FRAGMENT_SHADER,`
    precision highp float;
    uniform sampler2D plate;
    in vec2 uv;
    out vec4 color;
    void main(){color=texture(plate,uv);}`);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  const textures=["plate","depthTex"].map((name,i)=>{
    const tex=gl.createTexture();
    gl.activeTexture(gl.TEXTURE0+i); gl.bindTexture(gl.TEXTURE_2D,tex);
    for (const k of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D,k,gl.CLAMP_TO_EDGE);
    for (const k of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D,k,gl.LINEAR);
    gl.uniform1i(gl.getUniformLocation(program,name),i);
    return tex;
  });
  return function render(image,field,truck) {
    if (gl.isContextLost()) return image;
    const w=image.width,h=image.height;
    if (canvas.width!==w || canvas.height!==h) { canvas.width=w;canvas.height=h; }
    gl.viewport(0,0,w,h);
    gl.enable(gl.DEPTH_TEST);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    textures.forEach((tex,i)=>{
      gl.activeTexture(gl.TEXTURE0+i);gl.bindTexture(gl.TEXTURE_2D,tex);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,i?field.preview:image);
    });
    const nx=Math.ceil(w/4),ny=Math.ceil(h/4);
    gl.uniform2f(gl.getUniformLocation(program,"cells"),nx,ny);
    gl.uniform1f(gl.getUniformLocation(program,"truck"),truck*.0007);
    gl.drawArrays(gl.TRIANGLES,0,nx*ny*6);
    return canvas;
  };
}
