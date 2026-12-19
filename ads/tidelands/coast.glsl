#version 330
uniform float t,cut,flood,level,dusk,night,swell,fort;
uniform mat4 view,light;
uniform vec3 sun,eye;
uniform sampler2D noiseMap;
float ns(vec2 uv){return textureLod(noiseMap,uv/128.,0.).x;}
float fb(vec2 uv){return .57*ns(uv)+.27*ns(uv*2.08+6.2)+.16*ns(uv*4.2);}
float sand(vec2 v){
 float r=length(v+vec2(1,0)),c=fb(v*2.1)-.5;
 float beach=.045-.167*v.x+.16*sin(.77*v.y-.25)+.095*cos(1.4*v.y+.5*v.x)+.136*c;
 beach+=.115*sin(v.x*1.35+v.y*1.6)*smoothstep(3.,6.,r);
 float channel=smoothstep(.04,.34,cut)*smoothstep(-.1,.69,v.x)*(1.-smoothstep(.07+cut*.55,.36+cut*.79,abs(v.y+.065*sin(v.x*6.)+.18*c)));
 float d=abs(r-2.42+.1*c);
 float ring=mix(-.29,.68,1.-smoothstep(.23,.94,d))+.115*c;
 float z=mix(-.35+.095*sin(v.y*2.+v.x),beach,smoothstep(2.35,3.35,r));
 z=mix(max(z,ring),z,smoothstep(.78,.97,d));
 z=mix(z,min(z,-.295-.044*v.x+.13*c),channel*cut);
 return mix(beach,z,fort)+.022*c+.006*(ns(9.*v)-.5);
}
#ifdef VERTEX
in vec3 pos;
in vec3 norm;
in vec4 b0,b1,b2,paint;
out vec3 world,N,color;
flat out float type;
void main(){
 vec3 p=pos;
 type=paint.w;
 if(type<-.5){
   p.z=sand(p.xy);
   N=normalize(vec3(p.z-sand(p.xy+vec2(.024,0)),p.z-sand(p.xy+vec2(0,.024)),.024));
 }else{
   mat3 m=mat3(b0.xyz,b1.xyz,b2.xyz);
   p=m*p+vec3(b0.w,b1.w,b2.w);
   N=normalize(m*(norm/vec3(dot(b0.xyz,b0.xyz),dot(b1.xyz,b1.xyz),dot(b2.xyz,b2.xyz))));
 }
 world=p;color=paint.rgb;
 gl_Position=view*vec4(p,1.);
}
#else
in vec3 world,N,color;
flat in float type;
out vec4 frag;
uniform sampler2DShadow shade;
uniform vec3 crab,turtle;
float hash(vec2 p){vec3 a=fract(p.xyx*.1031);a+=dot(a,a.yzx+33.33);return fract((a.x+a.y)*a.z);}
float shadow(vec3 p){
 vec3 uv=(light*vec4(p,1.)).xyz*.5+.5;
 if(max(abs(uv.x-.5),abs(uv.y-.5))>.496)return 1.;
 float s=0.;
 for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++)
  s+=texture(shade,uv+vec3(float(i)*.00031,float(j)*.00031,-.00039));
 return s/9.;
}
float water(vec2 p){
 float waves=.118*sin(t*1.18+p.x*1.18+.45*sin(p.y*1.7+t*.38))+.049*cos(.81*t+p.x*2.8-p.y*1.83)+.025*sin(t*2.08+p.y*4.1+p.x*3.);
 float sea=level+swell*waves+flood*exp(-pow(abs((p.x-1.6)*.19),2.));
 float access=smoothstep(.45,2.,p.x)*smoothstep(.34,1.,cut);
 float rim=smoothstep(2.03,2.82,length(p+vec2(1,0)));
 float pool=-.073+.014*sin(p.x*3.+t*1.66+.6*sin(3.*p.y+t))+.74*flood;
 return mix(pool,sea,mix(1.,max(rim,access),fort))+.048*(fb(p*3.+vec2(.79*t,-.34*t))-.5);
}
void main(){
 vec3 p=world,n=normalize(N),v=eye;
 float sh=shadow(p+n*.006);
 float lit=type==5.?abs(dot(sun,n)):max(dot(sun,n),0.);
 float h=water(p.xy),dep=h-p.z;
 vec3 base=color;
 float grain=hash(floor(p.xy*410.+p.z*36.))-.5;
 float wet=1.-smoothstep(.0,.32,-dep);
 if(type<-.5 || type==1.){
   base=mix(vec3(.982,.831,.605),vec3(.879,.661,.414),smoothstep(.26,.86,fb(p.xy*1.5)));
   base+=.022*sin(p.y*23.+6.*sin(p.x*2.)+13.*fb(p.xy*1.2))+.044*grain+.033*(ns(65.*p.xy)-.5);
   base*=1.-.19*wet;
   if(type<-.5){
    base*=1.-.2*exp(-8.*dot(p.xy-crab.xy,p.xy-crab.xy))-.19*exp(-6.*dot(p.xy-turtle.xy,p.xy-turtle.xy));
   }
 }
 float gloss=type==2.?.26:type==3.?.52:.065;
 float spec=pow(max(0.,dot(n,normalize(sun+v))),type==3.?95.:36.)*sh;
 vec3 col=base*(vec3(.54,.622,.74)*(.78+.18*n.z)+vec3(.649,.536,.37)*(lit*sh+.10));
 col+=vec3(1.,.88,.68)*spec*gloss+.072*base*pow(1.-max(0.,dot(v,n)),3.);
 col*=mix(vec3(1),vec3(1.09,.815,.76),dusk);
 if(type==4.)col=color;
 if(dep>-.02){
  vec2 q=p.xy+eye.xy*(dep/eye.z);
  dep=water(q)-p.z;
  if(dep>0.){
   float mind=clamp(dep*.8,0.,1.);
   vec2 st=q*vec2(2.4,3.2);
   vec2 a=vec2(t*.57,-t*.33);
   float e=fb(st+a),b=fb(st*1.64-a.yx*1.1);
   float ripple=ns(st*5.+a*2.)-.5;
   float caustic=1.-smoothstep(.0,.067,abs(e-b+.07*sin(p.y*7.+t)));
   vec3 blue=mix(vec3(.12,.79,.78),vec3(.033,.323,.672),smoothstep(.03,1.12,dep+.26*(b-.5)));
   blue=mix(blue,vec3(.035,.165,.428),smoothstep(1.3,3.3,dep));
   vec3 bottom=col*vec3(.72,1.04,1.1)+caustic*.089*sh;
   float op=1.-exp(-dep*1.25);
   if(type>=2.)op*=.63;
   col=mix(mix(col,bottom,smoothstep(.0,.21,dep)),blue,op);
   float g=ns(vec2(q.x*4.+q.y*.5,q.y*9.)+a*1.35+e*1.7);
   col+=vec3(.15,.23,.27)*((e-.44)+.42*(g-.48)+.22*ripple);
   float gleam=smoothstep(.814,.973,g+.23*(b-.48)+.09*ripple);
   col+=vec3(1.,.965,.82)*gleam*sh*(.23+.6*smoothstep(-.4,.95,sin(q.y*.91+q.x*.4-t*.15)));
   float glow=pow(max(.0,1.-abs(q.y*.15+.31+(.4-e)*.87)),6.);
   col+=dusk*glow*vec3(.61,.345,.13)*(.4+g*g);
   float outside=mix(1.,smoothstep(1.82,2.6,length(q+vec2(1,0))),fort);
   float f=fb(q*14.+e*2.+vec2(t*1.1,t*.13));
   float surf=dep+.14*(e-.5)+.058*(f-.5)+.014*grain;
   float lace=1.-smoothstep(.015,.065,abs(surf-.038));
   float cells=1.-smoothstep(.026,.092,abs(f-.49));
   float foam=max(lace,1.09*cells*(1.-smoothstep(.045,.203,surf)))*(.74+.26*g);
   float breaker=abs(sin(t*.59+q.x*.59+.33*sin(q.y*1.8+t*.31)+.5*e)-.93);
   foam=max(foam,cells*(1.-smoothstep(.008,.04,breaker))*.47*(1.-smoothstep(.33,1.12,dep)));
   foam*=mix(.18,1.,max(outside,flood))*smoothstep(0.,.012,dep);
   if(type>=2.)foam*=.42;
   float crest=(1.-smoothstep(.012,.112,abs(dep-.155-.38*(e-.5))))*smoothstep(.39,.60,f)*outside;
   if(type<1.5)foam=max(foam,.71*crest);
   col=mix(col,vec3(.935,.973,1.)+sh*.12,foam);
   col=mix(col,vec3(.065,.31,.535),.046*mind);
  }
 }
 col=mix(col,vec3(.044,.075,.19)+col*vec3(.43,.64,.92)+.14*pow(max(0.,col.b),4.),night);
 frag=vec4(clamp(col,0.,1.),1.);
}
#endif


