// Embedded in the isolated animation worker. The CPU wave field runs at 30 Hz
// regardless of export rate. Seeking backwards replays the same seeded impulses.
export function createCinematic(w,h,cfg){
  const out=new OffscreenCanvas(w,h);
  const gl=out.getContext("webgl2",{alpha:true,depth:true,antialias:true,preserveDrawingBuffer:false});
  if(!gl)throw Error("Cinematic Engine requires WebGL 2. Enable graphics acceleration or disable the cinematic pass.");
  const V=`#version 300 es
  void main(){
    vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);
    gl_Position=vec4(p*2.-1.,0.,1.);
  }`;
  const F=`#version 300 es
  precision highp float;
  uniform sampler2D img,field,geometry;
  uniform vec2 size,sun,aim;
  uniform vec4 camera;
  uniform float seconds,shafts,haze,bloom,focus,exposure,ripples,wind;
  uniform int look,surface;
  out vec4 color;
  float lum(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
  float hash(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
  vec3 plate(vec2 p){
    vec2 uv=clamp(p,vec2(.0002),vec2(.9998));
    vec4 obj=texture(geometry,vec2(uv.x,1.-uv.y));
    return obj.rgb+(1.-obj.a)*texture(img,uv).rgb;
  }
  void main(){
    vec2 uv=vec2(gl_FragCoord.x/size.x,1.-gl_FragCoord.y/size.y);
    vec2 v=uv-.5;
    float edge=smoothstep(.22,.69,length(v));
    vec2 p=camera.z==1.?uv:camera.xy+v/camera.z;
    float shine=0.,pool=0.;
    if(surface!=0){
      vec2 at=uv;
      if(surface==2){
        float depth=clamp((uv.y-.833)*6.,0.,1.);
        pool=smoothstep(.833,.838,uv.y);
        at.y=depth;
        p.y=mix(p.y,camera.y+(.335-.72*depth)/camera.z,pool);
      }
      vec2 slope=texture(field,at).rg*2.-1.;
      float amp=surface==2?pool:edge*edge;
      vec2 swell=vec2(sin(99.*uv.y+seconds*2.4),cos(uv.x*21.+seconds+uv.y*123.));
      p+=amp*(slope*vec2(.034,.061)+swell*wind*.005);
      shine=amp*smoothstep(.23,.77,dot(slope,vec2(-.45,-1.)));
    }
    vec3 base=plate(p);
    vec3 blur=vec3(0.),halo=vec3(0.);
    float dist=length((p-aim)*vec2(size.x/size.y,1.))*camera.z;
    float defocus=camera.w*smoothstep(.095,.46,dist);
    float radius=(1.+12.*focus*edge*edge+defocus*8.)/camera.z;
    for(int i=0;i<8;i++){
      float a=float(i)*2.399963;
      vec2 off=vec2(cos(a),sin(a))*sqrt((float(i)+1.)*.125)/size.y;
      off.x*=size.y/size.x;
      blur+=plate(p+off*radius*size.y/560.);
      vec3 c=plate(p+off*.024*size.y);
      halo+=c*max(0.,lum(c)-.67);
    }
    base=mix(base,blur*.125,min(.95,focus*edge*1.5+defocus*1.8));
    // Screen-space integration of light scattered along a ray toward the key.
    vec2 ray=sun-p;
    float sum=0.,weight=1.;
    for(int i=0;i<18;i++){
      float z=(float(i)+.5)/18.;
      vec2 s=p+ray*z*.87;
      float trans=smoothstep(.39,.92,lum(plate(s)));
      sum+=trans*weight;weight*=.945;
    }
    float d=length(ray*vec2(size.x/size.y,1.));
    vec3 light=look==2?vec3(.42,.7,1.):vec3(1.,.75,.41);
    float bands=.7+.3*sin(atan(ray.x,ray.y)*43.+.42*sin(seconds*.9));
    vec3 c=pow(max(base,vec3(0.)),vec3(2.2));
    c*=exp2((exposure-.5)*2.);
    if(look==0)c*=mix(vec3(.82,.99,1.16),vec3(1.13,1.01,.92),smoothstep(.0,.68,lum(c)));
    if(look==2)c*=vec3(.51,.78,1.24);
    if(look==3)c*=vec3(1.3,.96,.69);
    c+=halo*bloom*.103;
    c+=light*shafts*sum*.038*exp(-2.45*d)*bands;
    c=mix(c,light*.58,haze*.31*(1.-uv.y)*(.24+edge));
    c=mix(c,c*vec3(.32,.54,.79)+vec3(.01,.034,.06),pool);
    c+=shine*.42*light;
    c*=1.-edge*focus*.48;
    c=c/(1.+.21*c);
    color=vec4(pow(c,vec3(.4545))+(hash(gl_FragCoord.xy)-.5)*.006,1.);
  }`;
  const MV=`#version 300 es
  layout(location=0) in vec3 position;
  layout(location=1) in vec2 st;
  layout(location=2) in float part;
  uniform vec2 size,center;
  uniform float angle,radius;
  out vec3 pos;
  out vec2 tex;
  flat out float id;
  void main(){
    vec3 p=position;
    p.xy=mat2(cos(angle),sin(angle),-sin(angle),cos(angle))*p.xy;
    float z=1.-p.z*.15;
    vec2 screen=(center/size*2.-1.)*z + p.xy*2.*radius/size;
    gl_Position=vec4(screen.x,-screen.y,-p.z*.18,z);
    pos=p;tex=st;id=part;
  }`;
  const MF=`#version 300 es
  precision highp float;
  in vec3 pos;
  in vec2 tex;
  flat in float id;
  uniform vec3 tint,lightDir;
  uniform float roughness,metallic,opacity;
  out vec4 color;
  void main(){
    vec3 N=normalize(cross(dFdx(pos),dFdy(pos)));
    if(N.z<0.)N=-N;
    vec3 L=normalize(lightDir),V=normalize(vec3(0.,0.,6.67)-pos),H=normalize(V+L);
    vec3 albedo=tint;
    if(id==1.){
      // Pigment, dark veins and pale marginal spots on the curved wing mesh.
      float rib=abs(fract(tex.x*8.+tex.y*.43)-.5);
      float rim=smoothstep(.76,.88,tex.y);
      albedo=mix(tint*1.24,tint*.42,tex.y);
      albedo=mix(albedo,vec3(.025,.013,.022),max(rim,1.-smoothstep(.012,.065,rib)));
      if(length(vec2((tex.y-.883)*4.,rib-.27))<.122)albedo=vec3(.98,.85,.58);
    }else if(id==2.)albedo=vec3(.04,.023,.02);
    else if(id==3.)albedo=vec3(.035,.18,.27);
    float nl=max(dot(N,L),0.),nv=max(dot(N,V),.01),nh=max(dot(N,H),0.);
    float a=pow(max(.12,roughness),4.);
    float D=a/(3.141593*pow(nh*nh*(a-1.)+1.,2.)+.00001);
    float k=(roughness+1.)*(roughness+1.)/8.;
    float G=nv/(nv*(1.-k)+k)*nl/(nl*(1.-k)+k);
    vec3 F0=mix(vec3(.04),albedo,metallic);
    vec3 F=F0+(1.-F0)*pow(1.-clamp(dot(V,H),0.,1.),5.);
    vec3 spec=D*G*F/(4.*nl*nv+.001);
    vec3 c=(albedo*(1.-metallic)*(1.-F)*.68+spec)*nl*1.65;
    c+=albedo*(.31+.17*N.y)+F*pow(1.-nv,3.);
    if(id==1.)c+=albedo*.31;
    color=vec4(pow(max(vec3(0.),c),vec3(.4545)),opacity);
  }`;
  function program(vertex,fragment){
    const p=gl.createProgram();
    for(const [type,src] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]){
      const s=gl.createShader(type);
      gl.shaderSource(s,src);gl.compileShader(s);
      if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
      gl.attachShader(p,s);gl.deleteShader(s);
    }
    gl.linkProgram(p);
    if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));
    gl.useProgram(p);
    const uniforms=new Map();
    return {use:()=>gl.useProgram(p),set(name,...v){
      if(!uniforms.has(name))uniforms.set(name,gl.getUniformLocation(p,name));
      gl["uniform"+v.length+"f"](uniforms.get(name),...v);
    },index:(name,i)=>gl.uniform1i(gl.getUniformLocation(p,name),i)};
  }
  const screen=program(V,F),body=program(MV,MF);
  const nx=128,ny=80,n=nx*ny;
  let now=new Float32Array(n),old=new Float32Array(n),step=0;
  const normals=new Uint8Array(n*2);
  function waves(time){
    const end=Math.floor(time*30+.001);
    if(step>end){now.fill(0);old.fill(0);step=0;}
    while(step<end){
      step++;
      if((step*37%100)<cfg.ripples){
        const x=4+(step*97%119),y=4+(step*53%71);
        now[y*nx+x]+=.65+cfg.ripples*.012;
      }
      for(let j=nx+1;j<n-nx-1;j++){
        if(j%nx===0||j%nx===nx-1)continue;
        const lap=now[j-1]+now[j+1]+now[j-nx]+now[j+nx]-4*now[j];
        old[j]=(2*now[j]-old[j]+.37*lap)*.978;
      }
      [now,old]=[old,now];
    }
    normals.fill(128);
    for(let i=nx+1;i<n-nx-1;i++){
      normals[i*2]=Math.min(255,Math.max(0,128+135*(now[i-1]-now[i+1])));
      normals[i*2+1]=Math.min(255,Math.max(0,128+135*(now[i-nx]-now[i+nx])));
    }
    gl.activeTexture(gl.TEXTURE1);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RG8,nx,ny,0,gl.RG,gl.UNSIGNED_BYTE,normals);
  }
  for(const slot of [gl.TEXTURE0,gl.TEXTURE1,gl.TEXTURE2]){
    gl.activeTexture(slot);gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
    for(const f of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,f,gl.LINEAR);
    for(const f of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,f,gl.CLAMP_TO_EDGE);
  }
  const mesh=gl.createVertexArray(),buffer=gl.createBuffer();
  gl.bindVertexArray(mesh);gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  for(const [i,count,offset] of [[0,3,0],[1,2,12],[2,1,20]]){
    gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,count,gl.FLOAT,false,24,offset);
  }
  const tau=Math.PI*2,sin=Math.sin,cos=Math.cos,verts=[];
  function patch(n,m,part,shape){
    let prev;
    for(let i=0;i<=n;i++){
      const row=[];
      for(let j=0;j<=m;j++){
        const a=i/n,b=j/m;
        row.push([...shape(a,b),a,b,part]);
        if(i&&j)verts.push(...prev[j-1],...row[j-1],...row[j],...prev[j-1],...row[j],...prev[j]);
      }
      prev=row;
    }
  }
  function sphere(x,y,z,rx,ry,rz,part,n=12){
    patch(n,n/2,part,(u,v)=>[x+rx*cos(u*tau)*sin(v*Math.PI),y+ry*sin(u*tau)*sin(v*Math.PI),z+rz*cos(v*Math.PI)]);
  }
  function butterfly(p,time){
    const flight=p.air??1;
    const flap=.56+.52*(flight*p.beat+(1-flight)*sin(time*8));
    for(const side of [-1,1]){
      // Two curved membranes per side share a hinge along the thorax.
      for(const hind of [false,true])patch(24,7,1,(u,v)=>{
        const a=hind ? .03+u*1.25:-1.14+u*1.22;
        const length=(hind ? .64:1.04)*(.38+.62*Math.pow(Math.max(.001,sin(Math.PI*u)),.39))*(1+.024*cos(u*37));
        const l=length*v,arc=flap+.24*v+.09*side*sin(time*6)+.09*(hind?1:0);
        return [side*(.018+cos(a)*l*cos(arc)),sin(a)*l+(hind ? .12:-.06),sin(arc)*l*cos(a)-.16*v*v];
      });
      patch(10,4,2,(u,v)=>[side*(.018+u*.14)+.008*cos(v*tau),-.12-.22*u+.04*u*u,.05+.08*u+.008*sin(v*tau)]);
      sphere(side*.158,-.3,.13,.017,.024,.016,2,8);
    }
    sphere(0,.035,.035,.054,.225,.06,2);sphere(0,-.146,.045,.072,.077,.068,2);
  }
  function orbit(t){
    sphere(0,0,0,.32,.32,.32,3,30);
    for(let i=0;i<3;i++){
      const phase=t*(.35+.14*i)+i*2.15,lean=.56+.43*i;
      function spin(x,y,z){
        const b=y*cos(lean)-z*sin(lean);
        return [x*cos(phase)-b*sin(phase),b*cos(phase)+x*sin(phase),y*sin(lean)+z*cos(lean)];
      }
      patch(68,10,0,(u,v)=>{
        const r=.54+i*.208+.029*cos(v*tau);
        return spin(r*cos(u*tau),r*sin(u*tau),.029*sin(v*tau));
      });
      const r=.54+i*.208;
      sphere(...spin(r*cos(t+i),r*sin(t+i),0),.076,.076,.076,0);
    }
  }
  screen.use();screen.index("img",0);screen.index("field",1);screen.index("geometry",2);
  screen.set("size",w,h);screen.set("sun",cfg.lightX/100,cfg.lightY/100);
  screen.index("surface",["off","glass","lake"].indexOf(cfg.surface));
  screen.index("look",["anime realistic","neutral","moonlight","amber"].indexOf(cfg.look));
  for(const key of ["shafts","haze","bloom","focus","exposure","wind","ripples"])screen.set(key,cfg[key]/100);
  body.use();body.set("size",w,h);
  body.set("roughness",cfg.roughness/100);body.set("metallic",cfg.metallic/100);
  body.set("tint",...({gold:[1,.34,.033],copper:[.86,.13,.046],sapphire:[.025,.34,.91],pearl:[.98,.86,.72]})[cfg.material]);
  const tracks=[],anchors=new Map();
  return {
    anchor:(name,x,y)=>anchors.set(name,[x,y]),
    track(matrix,beat,air,opacity){
      anchors.set("butterfly",[matrix.e/w,matrix.f/h]);
      tracks.push({x:matrix.e,y:matrix.f,angle:Math.atan2(matrix.b,matrix.a),radius:Math.hypot(matrix.a,matrix.b)*48,beat,air,opacity});
    },
    render(canvas,time,u){
      if(gl.isContextLost())throw Error("WebGL context lost. Reopen the preview.");
      gl.bindVertexArray(null);gl.disable(gl.DEPTH_TEST);gl.disable(gl.BLEND);
      gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
      waves(time);
      gl.activeTexture(gl.TEXTURE0);
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,canvas);
      // Composite the depth-tested mesh before lighting so it also casts a reflection.
      gl.enable(gl.DEPTH_TEST);gl.enable(gl.BLEND);gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);
      gl.bindVertexArray(mesh);body.use();
      if(cfg.subject==="orbit")tracks.push({x:w*.5,y:h*.46,radius:Math.min(w,h)*.325,angle:0,opacity:1});
      for(const item of tracks){
        verts.length=0;
        if(cfg.subject==="orbit")orbit(time);else butterfly(item,time);
        body.set("center",item.x,item.y);body.set("angle",item.angle);
        body.set("radius",item.radius*(.5+cfg.scale/100));body.set("opacity",item.opacity);
        body.set("lightDir",cfg.lightX/100-item.x/w,cfg.lightY/100-item.y/h,.54);
        gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(verts),gl.DYNAMIC_DRAW);
        gl.drawArrays(gl.TRIANGLES,0,verts.length/6);
      }
      tracks.length=0;
      gl.activeTexture(gl.TEXTURE2);
      gl.copyTexImage2D(gl.TEXTURE_2D,0,gl.RGBA,0,0,w,h,0);
      gl.bindVertexArray(null);gl.disable(gl.DEPTH_TEST);gl.disable(gl.BLEND);
      const lens=cameraAt(cfg.camera,u*100,anchors);
      this.warning=cfg.camera?.length?framingWarning(lens,anchors):"";
      anchors.clear();
      screen.use();screen.set("camera",lens.x/100,lens.y/100,lens.zoom/100,lens.blur/100);
      screen.set("aim",...lens.aim);
      screen.set("seconds",time);gl.drawArrays(gl.TRIANGLES,0,3);
      if(gl.getError()!==gl.NO_ERROR)throw Error("Cinematic rendering failed. Check WebGL or turn off Cinematic.");
      return out.transferToImageBitmap();
    }
  };
}
